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
from unittest.mock import Mock, call, patch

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


class ApplyTests(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        work = Path(stack.enter_context(TemporaryDirectory()))
        self.root = work / "open-tofu/router-os"
        self.root.mkdir(parents=True)
        stack.enter_context(patch.object(
            open_tofu, "ROOT_MODULE", str(self.root)
        ))
        self.steps = Mock()
        self.command = self.steps.run
        stack.enter_context(patch.object(
            open_tofu, "_run", self.command
        ))
        self.output = io.StringIO()
        stack.enter_context(redirect_stdout(self.output))
        stack.enter_context(redirect_stderr(self.output))

    def result(self, *replies):
        self.command.side_effect = replies
        hardware = {"factory_names": {"port": "ether4"}}
        reason = open_tofu.apply(
            hardware, "private", "public", self.steps.wait_for_rules
        )
        self.assertEqual(self.output.getvalue(), "")
        if reason is not None:
            self.assertIn(reason, CONSOLE_FAILURES["applied"])
        return reason

    def test_apply_checked_plan_then_require_no_changes(self):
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
            success,
            success,
            (0, show(IMPORT, CREATE)),
            (1, output),
            success,
            success,
        )
        self.assertIsNone(reason)
        expected = [
            call.run(
                env, "init", "-backend=false", "-input=false",
                "-lockfile=readonly", "-plugin-dir=/mirror",
            ),
            call.run(
                env, "plan", "-input=false", "-json",
                f"-out={open_tofu.FIRST_PLAN}",
            ),
            call.run(env, "show", "-json", open_tofu.FIRST_PLAN),
            call.run(
                env, "plan", "-input=false", "-json",
                f"-var=router_ca_file={self.root}/unrelated.crt",
            ),
            call.run(
                env, "apply", "-input=false", open_tofu.FIRST_PLAN
            ),
            call.wait_for_rules(),
            call.run(
                env, "plan", "-input=false", "-json",
                "-detailed-exitcode",
            ),
        ]
        self.assertEqual(self.steps.mock_calls, expected)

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

    def test_stop_at_the_first_failed_command(self):
        success = (0, b"")
        error = (1, b"")
        killed = (-9, b"")
        changes = show(IMPORT, CREATE)
        saved = [success, success]
        checked = [*saved, (0, changes), (1, REFUSAL)]
        applied = [*checked, success]

        for command, previous, failure, expected in (
            ("init", [], error, "plan failed"),
            ("plan", [success], error, "plan failed"),
            ("show", saved, (1, changes), "plan failed"),
            ("apply", checked, error, "apply failed"),
            ("apply", checked, killed, "apply failed"),
            ("final plan", applied, (2, b""), "changes remain"),
            ("final plan", applied, error, "plan failed"),
            ("final plan", applied, killed, "plan failed"),
        ):
            with self.subTest(command=command, status=failure[0]):
                replies = [*previous, failure]
                self.steps.reset_mock()

                reason = self.result(*replies)
                self.assertEqual(reason, expected)
                if command == "apply":
                    self.steps.wait_for_rules.assert_not_called()
                self.assertEqual(
                    self.command.call_count, len(replies)
                )

    def test_unexpected_changes_refuse_the_plan(self):
        result = show(IMPORT, CREATE, {"actions": ["update"]})

        event = self.result((0, b""), (0, b""), (0, result))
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
    def run_command(self, script, *, provider=False, cancel=False):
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
            mode = "wait" if cancel else "exit"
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
            return open_tofu._run({}, "plan", "-json")

    def test_killed_command_preserves_signal_and_json(self):
        script = """
import signal
import sys
print("warning", file=sys.stderr)
print("{}", flush=True)
signal.raise_signal(signal.SIGKILL)
"""

        status, output = self.run_command(script)
        self.assertEqual(status, -signal.SIGKILL)
        self.assertEqual(json.loads(output), {})

    def test_provider_stops_after_exit_or_cancellation(self):
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                self.check_provider_exit(cancel)

    def check_provider_exit(self, cancel):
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
            self.assertEqual(self.leader.returncode, -signal.SIGKILL)
        else:
            result = self.run_command(script, provider=True)
            self.assertEqual(result, (0, b""))

        if not select.select([self.provider], [], [], 1)[0]:
            signal.pidfd_send_signal(self.provider, signal.SIGKILL)
            self.fail("Provider survived the command.")
