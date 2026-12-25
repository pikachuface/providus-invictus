import io
import json
import os
import select
import signal
import subprocess
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch

from tools.lab.adapters import chr_console, open_tofu
from tools.lab.execution.supervisor import CONSOLE_FAILURES


# Captured from the provider. Preserve the complete diagnostic.
SUMMARY = (
    'Get "https://10.10.99.1/rest/system/resource": '
    "tls: failed to verify certificate: x509: "
    "certificate signed by unknown authority "
    '(possibly because of "crypto/rsa: verification error" while '
    'trying to verify candidate authority certificate "10.10.99.1")'
)
REFUSAL = json.dumps({
    "@level": "error",
    "@message": f"Error: {SUMMARY}",
    "@module": "tofu.ui",
    "type": "diagnostic",
    "diagnostic": {
        "severity": "error",
        "summary": SUMMARY,
        "detail": "",
    },
}).encode()
IMPORT = {"actions": ["no-op"], "importing": {"id": "name=lan"}}
CREATE = {"actions": ["create"]}


def show(*changes):
    resources = [{"change": change} for change in changes]
    return json.dumps({"resource_changes": resources}).encode()


class PlanTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        work = Path(stack.enter_context(TemporaryDirectory()))
        self.root = work / "open-tofu/router-os"
        self.root.mkdir(parents=True)
        stack.enter_context(patch.object(
            open_tofu, "ROOT_MODULE", str(self.root)
        ))
        self.command = stack.enter_context(
            patch.object(open_tofu, "_run")
        )
        self.output = io.StringIO()
        stack.enter_context(redirect_stdout(self.output))
        stack.enter_context(redirect_stderr(self.output))

    def result(self, *replies):
        self.command.side_effect = replies
        hardware = {"factory_names": {"port": "ether4"}}
        reason = open_tofu.plan(hardware, "private", "public")
        self.assertEqual(self.output.getvalue(), "")
        if reason is not None:
            self.assertIn(reason, CONSOLE_FAILURES["planned"])
        return reason

    def test_first_plan_then_reject_an_unrelated_issuer(self):
        env = {
            "HOME": "/work",
            "PATH": "/usr/bin",
            "CHECKPOINT_DISABLE": "1",
            "TF_IN_AUTOMATION": "1",
            "ROS_PASSWORD": "private",
        }
        success = (0, b"")
        output = b'{"@level":"info","type":"version"}\n' + REFUSAL

        reason = self.result(
            success, success, (0, show(IMPORT, CREATE)), (1, output)
        )
        self.assertIsNone(reason)
        expected = [
            call(
                env, "init", "-backend=false", "-input=false",
                "-lockfile=readonly", "-plugin-dir=/mirror",
            ),
            call(
                env, "plan", "-input=false", "-json",
                "-out=first.tfplan", seconds=5,
            ),
            call(env, "show", "-json", "first.tfplan"),
            call(
                env, "plan", "-input=false", "-json",
                f"-var=router_ca_file={self.root}/unrelated.crt",
                seconds=5,
            ),
        ]
        self.assertEqual(self.command.call_args_list, expected)

        variables = self.root / "lab.auto.tfvars.json"
        self.assertEqual(json.loads(variables.read_text()), {
            "router_address": "10.10.99.1",
            "router_ca_file": str(self.root / "api.crt"),
            "router_username": "opentofu",
            "hardware": {"factory_names": {"port": "ether4"}},
            "wan_ip_configuration": {
                "address_cidr": "192.0.2.2/24",
                "gateway": "192.0.2.1",
            },
        })
        trusted = (self.root / "api.crt").read_text()
        self.assertEqual(trusted, "public")
        saved = (self.root / "unrelated.crt").read_text()
        self.assertEqual(saved, open_tofu.UNRELATED_CERTIFICATE)

    def test_both_plans_repeat_after_a_standstill(self):
        stalled = (None, b"")
        success = (0, b"{}")

        reason = self.result(
            success,
            stalled, success,
            (0, show(IMPORT, CREATE)),
            stalled, (1, REFUSAL),
        )
        self.assertIsNone(reason)
        calls = self.command.call_args_list
        self.assertEqual(len(calls), 6)
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(calls[4], calls[5])

    def test_failed_command_cannot_prove_a_plan(self):
        for index, command in enumerate(("init", "plan", "show")):
            with self.subTest(command=command):
                replies = [
                    (0, b""),
                    (0, b""),
                    (0, show(IMPORT, CREATE)),
                    (1, REFUSAL),
                ]
                replies[index] = (1, replies[index][1])

                self.command.reset_mock()
                self.assertEqual(self.result(*replies), "plan failed")
                self.assertEqual(self.command.call_count, index + 1)

    def test_unexpected_changes_refuse_the_plan(self):
        result = show(IMPORT, CREATE, {"actions": ["update"]})

        event = self.result(
            (0, b""), (0, b""), (0, result), (1, REFUSAL)
        )
        self.assertEqual(event, "plan differs")

    def test_wrong_trust_requires_the_specific_refusal(self):
        warning = REFUSAL.replace(b'"error"', b'"warn"')
        expired = REFUSAL.replace(
            b"signed by unknown authority",
            b"has expired or is not yet valid",
        )
        other_host = REFUSAL.replace(b"10.10.99.1/", b"10.10.99.10/")
        other_path = REFUSAL.replace(b"/rest/system/resource", b"/")
        error = b'{"@level":"error","@message":"timeout"}'
        detail = json.dumps({
            "@level": "error",
            "@message": "timeout",
            "detail": f"Error: {SUMMARY}",
        }).encode()

        for status, output, expected in (
            (0, b"", "wrong certificate accepted"),
            (0, REFUSAL, "wrong certificate accepted"),
            (1, warning + b"\n" + error, "plan failed"),
            (1, error, "plan failed"),
            (1, expired, "plan failed"),
            (1, other_host, "plan failed"),
            (1, other_path, "plan failed"),
            (1, REFUSAL + b"\n" + error, "plan failed"),
            (1, REFUSAL + b"\n" + REFUSAL, "plan failed"),
            (1, detail, "plan failed"),
            (-9, REFUSAL, "plan failed"),
        ):
            with self.subTest(exit=status):
                event = self.result(
                    (0, b""), (0, b""), (0, show(IMPORT, CREATE)),
                    (status, output),
                )
                self.assertEqual(event, expected)

    def test_refusal_cannot_hide_a_malformed_last_event(self):
        with self.assertRaises(json.JSONDecodeError):
            self.result(
                (0, b""), (0, b""), (0, show(IMPORT, CREATE)),
                (1, REFUSAL + b"\n{"),
            )


class CommandTests(TestCase):
    def run_command(
        self, script, *, provider=False, cancel=False, seconds=None
    ):
        start = subprocess.Popen
        reader, writer = os.pipe()
        if not cancel:
            self.addCleanup(os.close, writer)

        def stand_in(args, **options):
            self.assertEqual(args[0], "/tofu")
            command = [sys.executable, "-ISB", "-c", script]
            if not provider:
                return start(command, **options)

            ready, notify = os.pipe()
            self.addCleanup(os.close, ready)
            self.addCleanup(os.close, notify)
            wait = cancel or seconds is not None
            mode = "wait" if wait else "exit"
            command.extend([str(notify), mode])
            self.leader = start(
                command, pass_fds=(notify,), **options
            )
            self.assertTrue(select.select([ready], [], [], 2)[0])
            self.provider = os.pidfd_open(int(os.read(ready, 32)))
            self.addCleanup(os.close, self.provider)
            if cancel:
                os.close(writer)
            return self.leader

        with (
            os.fdopen(reader) as control,
            patch.object(sys, "stdin", control),
            patch.object(open_tofu, "ROOT_MODULE", "/"),
            patch.object(subprocess, "Popen", stand_in),
        ):
            return open_tofu._run(
                {}, "plan", "-json", seconds=seconds
            )

    def test_warning_on_stderr_leaves_json_intact(self):
        script = 'import sys\nprint("warning", file=sys.stderr)'
        script += '\nprint("{}")'

        # A limit that doesn't expire changes nothing.
        status, output = self.run_command(script, seconds=2)
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output), {})

    def test_exit_between_timeout_and_kill_keeps_the_result(self):
        kill_group = os.killpg

        def wait_then_kill(pid, sig):
            # Leave the exit status for the worker to collect.
            os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
            kill_group(pid, sig)

        with (
            patch.object(select, "select", return_value=([], [], [])),
            patch.object(os, "killpg", wait_then_kill),
        ):
            for status in (1, 0):
                with self.subTest(status=status):
                    script = "print('done')\n"
                    script += f"raise SystemExit({status})"
                    result = self.run_command(script, seconds=0)
                    self.assertEqual(result, (status, b"done\n"))

    def test_provider_stops_after_exit_cancellation_or_timeout(self):
        for cancel, seconds in (
            (False, None),
            (True, None),
            (False, 0.05),
        ):
            with self.subTest(cancel=cancel, seconds=seconds):
                self.check_provider_exit(cancel, seconds)

    def check_provider_exit(self, cancel, seconds):
        # The stand-in reports its child's PID before it is stopped.
        script = """
import os
import signal
import sys
child = os.fork()
signal.alarm(5)
if not child:
    signal.pause()
os.write(int(sys.argv[1]), str(child).encode())
if sys.argv[2] == "wait":
    signal.pause()
"""
        if cancel:
            with self.assertRaises(chr_console.Cancelled):
                self.run_command(script, provider=True, cancel=True)
            self.assertLess(self.leader.returncode, 0)
        else:
            result = self.run_command(
                script, provider=True, seconds=seconds
            )
            expected_status = 0 if seconds is None else None
            self.assertEqual(result, (expected_status, b""))

        if not select.select([self.provider], [], [], 1)[0]:
            signal.pidfd_send_signal(self.provider, signal.SIGKILL)
            self.fail("Provider survived the command.")
