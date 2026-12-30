"""Apply the checked plan and require the next plan to be empty."""

import json
import os
import select
import signal
import subprocess
import sys

from tools.lab.adapters.chr_console import Cancelled
from tools.lab.models import first_plan
from tools.lab.models.connections import WAN_ADDRESS, WAN_GATEWAY


WORK = "/work"
ROOT_MODULE = f"{WORK}/open-tofu/router-os"
TOFU = "/tofu"
MIRROR = "/mirror"
FIRST_PLAN = "first.tfplan"
PLAN_FAILURE = "plan failed"
CHANGES_EXIT_CODE = 2
ROUTER_ADDRESS = "10.10.99.1"
# The provider first asks for the RouterOS version.
UNKNOWN_AUTHORITY_ERROR = (
    f'Error: Get "https://{ROUTER_ADDRESS}/rest/system/resource": '
    "tls: failed to verify certificate: x509: "
    "certificate signed by unknown authority"
)

# Same subject and IP as the guest. The signing key was discarded.
UNRELATED_CERTIFICATE = """\
-----BEGIN CERTIFICATE-----
MIIDHjCCAgagAwIBAgIUPCwKb88Jh15y4vm0cT1axV+S+NcwDQYJKoZIhvcNAQEL
BQAwFTETMBEGA1UEAwwKMTAuMTAuOTkuMTAgFw0yNjEyMjQyMjAwMDBaGA8yMTI2
MTEzMDIyMDAwMFowFTETMBEGA1UEAwwKMTAuMTAuOTkuMTCCASIwDQYJKoZIhvcN
AQEBBQADggEPADCCAQoCggEBAKnn17+91YexqF6tfzFFqQIAoHZFPDGs3o9Pe6qq
9rc+/Ykxgp7EpZels8BKVFpAvLmzhqx8nIx062rPC9iCVLiWlMrAts80s01FiiBx
fUPTUr+FIvhcqFfwoW2SUjD47xbJMZGpWPnt2wquGq80pQzMqBouxZyI1+YAUUpp
cINuJCH262kOrEJP9Ou3bs6qhvv8WBSibrpF7jFB6614as65D8R+Wtcf/dHQ34Wa
eoph0PvUnpVPAFee/WhfFpFyXGmaBQEk+0iwb2k9f6CN/vhILaOtaUfrDoAGJcQu
/qjUwwFN6cOHWhiRfuJQDmWBvROYdSvfADC7MelniJdBtscCAwEAAaNkMGIwHQYD
VR0OBBYEFLPRkcNX3j91vUDk49epuh2SbqyUMB8GA1UdIwQYMBaAFLPRkcNX3j91
vUDk49epuh2SbqyUMA8GA1UdEwEB/wQFMAMBAf8wDwYDVR0RBAgwBocECgpjATAN
BgkqhkiG9w0BAQsFAAOCAQEAFJVmFjhXkEPTKA2dZYKZZTotyJT1veSKjnbPsLII
P2YJYJf903Zjw0+Iyp6UsSo9B7+Gi9TTuSQO7lVpKAOZF1xr+XK4QjGr1dQ/Ef1B
W0AAfWUnmRt0PLP2vXUPvCoe9UHiarEoXKbt+hf7hWXGy92Ky7AwH6sw294NZ2/0
ND4vh5Nf/alPf/4wBgwZNLDstQ04yhQpwUty6uKcDYEz4o9RAiApAMXHkp7C4xCV
fev2YGMTlEHRDdqmMNBwb4P5OVGuM39ZXncWotvIq9r7fsRQNBPquV1Pe/efnDuA
sV3jYK2/4Ema0DF6bidM8pn01Dt5M2y+HBbUef4kjwiV5g==
-----END CERTIFICATE-----
"""


def _run(env, *args):
    # Unlike a pipe, a memory file never fills up and stalls tofu.
    fd = os.memfd_create("tofu")
    with os.fdopen(fd, "w+b") as output, subprocess.Popen(
        [TOFU, *args], cwd=ROOT_MODULE, env=env,
        stdin=subprocess.DEVNULL, stdout=output,
        stderr=subprocess.DEVNULL, start_new_session=True,
    ) as process:
        pidfd = os.pidfd_open(process.pid)
        try:
            # No time limit here. At its deadline the supervisor
            # closes the control pipe.
            ready, _, _ = select.select([sys.stdin, pidfd], [], [])
            if sys.stdin in ready:
                if sys.stdin.buffer.read(1):
                    raise ValueError("Expected control pipe closure.")
                raise Cancelled
        finally:
            # The provider must not outlive its command.
            os.killpg(process.pid, signal.SIGKILL)
            os.close(pidfd)
        output.seek(0)
        return process.wait(), output.read()


def _write(name, text):
    with open(f"{ROOT_MODULE}/{name}", "w") as target:
        target.write(text)


def apply(
    hardware, router_password, router_certificate, wait_for_rules,
):
    _write("api.crt", router_certificate)
    _write("unrelated.crt", UNRELATED_CERTIFICATE)
    _write("lab.auto.tfvars.json", json.dumps({
        "router_address": ROUTER_ADDRESS,
        "router_ca_file": f"{ROOT_MODULE}/api.crt",
        "router_username": "opentofu",
        "hardware": hardware,
        "wan_ip_configuration": {
            "address_cidr": f"{WAN_ADDRESS}/24",
            "gateway": WAN_GATEWAY,
        },
    }))
    env = {
        "HOME": WORK,
        "PATH": "/usr/bin",
        "CHECKPOINT_DISABLE": "1",
        "TF_IN_AUTOMATION": "1",
        "ROS_PASSWORD": router_password,
    }

    status, _ = _run(
        env, "init", "-backend=false", "-input=false",
        "-lockfile=readonly", f"-plugin-dir={MIRROR}",
    )
    if status:
        return PLAN_FAILURE

    # With -json, OpenTofu writes diagnostics to standard output.
    plan_args = ("plan", "-input=false", "-json")
    status, _ = _run(env, *plan_args, f"-out={FIRST_PLAN}")
    if status:
        return PLAN_FAILURE

    status, output = _run(env, "show", "-json", FIRST_PLAN)
    if status:
        return PLAN_FAILURE

    changes = json.loads(output).get("resource_changes", [])
    if not first_plan.accepts(changes):
        return "plan differs"

    # Show that the provider really checks the router's certificate.
    unrelated_ca = f"{ROOT_MODULE}/unrelated.crt"
    unrelated_ca_option = f"-var=router_ca_file={unrelated_ca}"
    status, output = _run(env, *plan_args, unrelated_ca_option)
    if status == 0:
        return "wrong certificate accepted"
    if status != 1:
        return PLAN_FAILURE
    events = map(json.loads, output.splitlines())
    errors = [
        event["@message"] for event in events
        if event["@level"] == "error"
    ]
    if len(errors) != 1 or not errors[0].startswith(
        UNKNOWN_AUTHORITY_ERROR
    ):
        return PLAN_FAILURE

    status, _ = _run(env, "apply", "-input=false", FIRST_PLAN)
    if status:
        return "apply failed"

    wait_for_rules()
    status, _ = _run(env, *plan_args, "-detailed-exitcode")
    if status == CHANGES_EXIT_CODE:
        return "changes remain"
    if status:
        return PLAN_FAILURE
    return None
