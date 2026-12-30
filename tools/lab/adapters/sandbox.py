"""Build the single supported workstation sandbox."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from tempfile import TemporaryFile

from . import worker


REPOSITORY = Path(__file__).parents[3]
HOME_SITE = REPOSITORY / "infrastructure/network/sites/home"
SCENARIO_MANIFEST = REPOSITORY / (
    "tests/scenarios/infrastructure/network/"
    "router-os-open-tofu/manifest.json"
)
RUNTIME = Path("/usr/lib64")
CHR_BIOS_SOURCE = "/usr/share/qemu/bios-256k.bin"

# Nothing else from a VLAN manifest may enter the sandbox.
VLAN_SETTING = re.compile(
    r"(vlan_id|subnet|gateway|dynamic_dhcp_enabled): [\w./]+"
    r"|dhcp_range:|  (start|end): [\w./]+"
)


def runtime_file(name):
    """Keep the original loader name but mount its checked target."""
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise ValueError("Invalid runtime library path.")
    target = (RUNTIME / name).resolve()
    if not target.is_relative_to(RUNTIME) or not target.is_file():
        raise ValueError(f"Expected a runtime file under {RUNTIME}.")
    return target


def plan_inputs():
    from . import chr_console, open_tofu

    # The runner checks exactly these files for links and changes.
    files = json.loads(SCENARIO_MANIFEST.read_text())["files"]
    scenario, = files.values()
    first_run = HOME_SITE / "open-tofu/router-os/first-run"
    inputs = {}
    for name in scenario["inputs"]:
        path = REPOSITORY / name
        if not path.is_relative_to(HOME_SITE):
            continue
        if path == first_run / "console.rsc":
            inputs[path] = chr_console.SCRIPT
        elif path == first_run / "imports.tf":
            inputs[path] = f"{open_tofu.ROOT_MODULE}/imports.tf"
        else:
            relative = path.relative_to(HOME_SITE)
            inputs[path] = f"{open_tofu.WORK}/{relative}"
    return inputs


def _network_settings(vlan_manifest):
    # Some YAML readers also break lines here, others don't.
    if re.search("[\x85\u2028\u2029]", vlan_manifest):
        raise ValueError("Unexpected line break in a VLAN manifest.")

    # Keep the owner's device list outside the sandbox. It must
    # come last. Comments may name devices too, so drop those as well.
    kept, devices = [], False
    for line in vlan_manifest.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if devices and line.startswith(" "):
            continue
        if line == "devices:" and not devices:
            devices = True
            continue
        if devices or not VLAN_SETTING.fullmatch(line):
            raise ValueError("Unexpected line in a VLAN manifest.")
        kept.append(line)
    return "\n".join(kept) + "\n"


def _vlan_copy(vlan, text):
    from ..models import access, connections

    settings = _network_settings(text)
    devices = access.DEVICES.get(vlan)
    if not devices:
        return settings

    gateway = connections.vlan_settings(settings).gateway
    settings += "devices:\n"
    for name, number in devices.items():
        address = connections.host_address(gateway, number)
        mac = connections.client_mac(address).hex(":")
        settings += (
            f"  {name}:\n"
            f"    ip_address: {address}\n"
            f"    mac_address: \"{mac}\"\n"
            "    address_assignment: dhcp\n"
        )
    return settings


def open_plan_mounts(pins, directory, identity):
    """Open the tools and copy the router files for one guest."""
    from . import chr_image, open_tofu
    from ..models import connections

    inputs = plan_inputs()
    vlans = {path.stem for path, target in inputs.items()
             if target.startswith(f"{open_tofu.WORK}/vlans/")}
    connections.validate(vlans)
    tofu, archive = chr_image.open_tools(pins, directory, identity)
    provider = "registry.opentofu.org/terraform-routeros/routeros"
    archive_name = chr_image.PROVIDER_ARCHIVE.name
    package = f"{open_tofu.MIRROR}/{provider}/{archive_name}"
    mounts = [
        ("--ro-bind-fd", tofu, open_tofu.TOFU),
        ("--ro-bind-fd", archive, package),
    ]
    for path, target in inputs.items():
        if target == f"{open_tofu.WORK}/names.yaml":
            # Keep home names private. Their devices are absent
            # here, so resolving those references would stop the plan.
            text = connections.names_yaml(vlans)
        else:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".yaml":
                text = _vlan_copy(path.stem, text)
        copy = pins.enter_context(TemporaryFile())
        copy.write(text.encode())
        copy.seek(0)
        mounts.append(("--ro-bind-data", copy.fileno(), target))
    return mounts


def command(
    marker: str, fault: str = "", *,
    disk_fd: int | None = None, console: str = "", mounts=(),
) -> list[str]:
    mode = None if disk_fd is None else "chr"
    if type(console) is not str:
        raise ValueError("Expected a console goal.")
    if console:
        if disk_fd is None or console not in worker.CONSOLE_GOALS:
            raise ValueError("Expected a CHR disk and console goal.")
        mode = console
    worker.validate(marker, fault, mode)
    if not os.getuid() or not os.geteuid():
        raise PermissionError("The lab requires an ordinary user.")

    if disk_fd is not None:
        if (
            type(disk_fd) is not int
            or disk_fd <= max(worker.STANDARD_FDS)
        ):
            raise ValueError("Expected a private disk descriptor.")
        if not stat.S_ISREG(os.fstat(disk_fd).st_mode):
            raise ValueError("Expected a regular disk file.")

    argv = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--unshare-user",
        "--die-with-parent",
        "--as-pid-1",
        "--new-session",
        "--clearenv",
        "--hostname", worker.HOSTNAME,
        "--chdir", "/",
        "--cap-drop", "ALL",
        "--cap-add", "CAP_NET_ADMIN",
        "--cap-add", "CAP_SYS_ADMIN",
        "--proc", "/proc",
        "--symlink", "usr/lib64", "/lib64",
    ]
    for device in ("/dev/null", "/dev/kvm", "/dev/net/tun"):
        argv.extend(["--dev-bind", device, device])

    # Pin this workstation's runtime. Missing libraries must stop
    # startup instead of exposing the whole library tree.
    # After upgrades, review non-frozen module paths from Python
    # -ISB with the worker imports, including fcntl and codecs.
    # Include os.py for Python prefix discovery. Follow readelf -d
    # NEEDED names recursively from the extensions and three tools.
    # Keep loader names in runtime.txt and repeat the opt-in checks.
    here = Path(__file__).parent
    libraries = (here / "runtime.txt").read_text().splitlines()
    if not libraries:
        raise ValueError("Empty runtime manifest.")
    for name in libraries:
        source = runtime_file(name)
        argv.extend(["--ro-bind", str(source), str(RUNTIME / name)])

    for tool in ("python3", "ip", "qemu-system-x86_64"):
        path = f"/usr/bin/{tool}"
        argv.extend(["--ro-bind", path, path])

    argv.extend([
        "--ro-bind", str(here / "worker.py"), "/worker.py",
    ])
    if disk_fd is not None:
        argv.extend([
            "--ro-bind", CHR_BIOS_SOURCE, worker.CHR_BIOS,
            "--bind-fd", str(disk_fd), worker.CHR_DISK,
        ])
    if console:
        modules = [
            "models/chr_interfaces.py",
            "adapters/chr_console.py",
        ]
        if console == "applied":
            from .open_tofu import WORK

            modules.extend([
                "models/first_plan.py",
                "adapters/open_tofu.py",
                "models/access.py",
                "models/connections.py",
                "models/packets.py",
                "adapters/traffic.py",
            ])
            argv.extend(["--tmpfs", "/tmp", "--tmpfs", WORK])
            for option, fd, target in mounts:
                argv.extend([option, str(fd), target])

        for path in modules:
            argv.extend([
                "--ro-bind", str(here.parent / path),
                f"/tools/lab/{path}",
            ])

    argv.extend([
        "--remount-ro", "/",
        "--",
        "/usr/bin/python3",
        "-ISB",
        "/worker.py",
        marker,
        fault,
    ])
    if mode is not None:
        argv.append(mode)
    return argv
