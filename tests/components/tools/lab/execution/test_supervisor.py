import json
import os
import signal
import subprocess
import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryFile
from unittest.mock import ANY, Mock, call, patch

from tools.lab.adapters import chr_image, sandbox
from tools.lab.execution import supervisor
from tools.lab.execution.lifetime import read_result


PYTHON = [sys.executable, "-I", "-B", "-S", "-c"]
DISK_GRANT = {
    "chr_directory": Path("/grant"),
    "chr_identity": (17, 93),
}
WORKER = """
import os
import sys
import time

print('creating', flush=True)
if sys.stdin.readline() != 'continue\\n':
    sys.exit(2)
"""
VERIFIED = """
print('verified', flush=True)
"""
READY = VERIFIED + """
assert sys.stdin.readline() == 'boot\\n'
print('ready', flush=True)
assert sys.stdin.read() == ''
"""
WARNING = "print('private text', file=sys.stderr)\n"
CLOSED = """
print('closed', flush=True)
"""
WAIT_FOR_CANCEL = VERIFIED + """
assert sys.stdin.readline() == 'boot\\n'
assert sys.stdin.read() == ''
"""
LAUNCHER = """
import sys

for line in sys.stdin:
    if line == 'creating\\n':
        print('continue', flush=True)
    if line == 'verified\\n':
        print('boot', flush=True)
    if line == 'ready\\n':
        print('stop', flush=True)
"""


def replace_once(source, old, new):
    matches = source.count(old)
    if matches != 1:
        raise AssertionError(
            f"Expected one occurrence of {old!r}, found {matches}"
        )
    return source.replace(old, new)


class SupervisorTests(unittest.TestCase):
    def console_run(self, source, goal="identified", **options):
        with (
            TemporaryFile() as disk,
            patch.object(chr_image, "open_disk", return_value=disk),
            patch.object(
                sandbox, "open_plan_mounts", return_value=()
            ),
        ):
            return self.exercise(
                WORKER + source,
                console=goal,
                **DISK_GRANT,
                **options,
            )

    @patch.object(supervisor, "RUN_SECONDS", 0)
    def test_console_requires_exact_goal_and_stop(self):
        for goal in ("authenticated", "identified", "applied"):
            with self.subTest(goal=goal):
                result = self.console_run(
                    replace_once(READY, "ready", goal) + CLOSED,
                    goal,
                    launcher=replace_once(LAUNCHER, "ready", goal),
                )
                self.assertEqual(result.last, goal)
                self.assertEqual(result.reason, "stop")
                self.assertEqual(result.disposal, "confirmed")
                self.assertEqual(result.exit_code, 0)
                self.assertFalse(result.error)

    def test_console_rejects_wrong_goal_and_unexpected_output(self):
        for event in (
            "ready",
            "authenticated",
            "private text",
            "plan differs",
        ):
            with self.subTest(event=event):
                result = self.console_run(
                    replace_once(READY, "ready", event) + CLOSED
                )
                self.assertEqual(result.last, "verified")
                self.assertEqual(result.disposal, "unconfirmed")
                self.assertIn("identified", result.error)
                self.assertNotIn("private text", str(result))

    def test_console_rejects_repeated_boot_after_identification(self):
        launcher = replace_once(LAUNCHER, "ready", "identified")

        result = self.console_run(
            replace_once(READY, "ready", "identified") + CLOSED,
            launcher=replace_once(launcher, "'stop'", "'boot'"),
        )
        self.assertIn("launcher request", result.error)
        self.assertNotEqual(result.reason, "stop")

    def test_lost_relay_cancels_console_before_proof(self):
        # Exit with boot queued or already forwarded.
        launcher = replace_once(
            LAUNCHER,
            "print('boot', flush=True)",
            "print('boot', flush=True)\n        break",
        )
        wait = VERIFIED + "sys.stdin.read()\n"

        result = self.console_run(wait + CLOSED, launcher=launcher)
        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "verified")
        self.assertEqual(result.disposal, "confirmed")

    def test_late_console_evidence_can_only_prove_disposal(self):
        for late in ("", "identified", "console failed"):
            with (
                self.subTest(late=late),
                patch.object(supervisor, "CONSOLE_SECONDS", 0.5),
            ):
                source = WAIT_FOR_CANCEL
                if late:
                    source += f"print({late!r})\n"

                result = self.console_run(source + CLOSED)
                self.assertEqual(result.reason, "deadline")
                self.assertEqual(result.last, "verified")
                self.assertEqual(result.disposal, "confirmed")
                self.assertFalse(result.error)

    def test_late_plan_refusal_cannot_confirm_identification(self):
        state = supervisor.Pending(
            event="identified", goal="identified", is_chr_guest=True
        )
        result = supervisor.Result(
            last="verified", reason="deadline", exit_code=0
        )

        with self.assertRaises(ValueError):
            supervisor._verify_cleanup(
                result, b"plan differs\nclosed\n", state
            )
        self.assertEqual(result.disposal, "unconfirmed")

    def test_rejected_console_proof_still_needs_cleanup(self):
        rejected = replace_once(READY, "ready", "console failed")

        result = self.console_run(rejected + CLOSED)
        self.assertEqual(result.reason, "console failed")
        self.assertEqual(result.last, "verified")
        self.assertFalse(result.error)
        self.assertEqual(result.disposal, "confirmed")

        result = self.console_run(rejected + CLOSED + WARNING)
        self.assertEqual(result.reason, "console failed")
        self.assertEqual(result.error, "CHR worker failed")
        self.assertFalse(result.cleanup_error)
        self.assertEqual(result.disposal, "confirmed")
        self.assertNotIn("private text", str(result))

        for fault, end in (
            ("missing closed", ""),
            ("nonzero exit", CLOSED + "sys.exit(1)"),
            ("duplicate closed", CLOSED + CLOSED),
        ):
            with self.subTest(fault=fault):
                result = self.console_run(rejected + end)
                self.assertEqual(result.disposal, "unconfirmed")
                self.assertNotIn("private text", str(result))

    def test_console_refusals_end_at_verified_only(self):
        for reason in (
            "console failed",
            "plan failed",
            "plan differs",
            "wrong certificate accepted",
            "apply failed",
            "changes remain",
            "traffic differs",
            "traffic differs: lab to internet blocked " + "x" * 800,
        ):
            with self.subTest(reason=reason):
                source = replace_once(READY, "ready", reason) + CLOSED
                result = self.console_run(source, "applied")
                self.assertEqual(result.reason, reason)
                self.assertEqual(result.last, "verified")
                self.assertEqual(result.disposal, "confirmed")
                self.assertFalse(result.error)
                evidence = json.dumps(asdict(result))
                self.assertEqual(read_result(evidence), result)

                result.reason = "deadline"
                result.disposal = "unconfirmed"
                pending = supervisor.Pending(
                    event="applied", goal="applied", is_chr_guest=True
                )
                supervisor._verify_cleanup(
                    result, f"{reason}\nclosed\n".encode(), pending
                )
                self.assertEqual(result.disposal, "confirmed")
                self.assertEqual(result.reason, "deadline")
                self.assertEqual(result.last, "verified")

    def test_only_traffic_can_include_printable_details(self):
        for reason in (
            "plan differs: detail",
            "traffic differs: bad\ttext",
            "traffic differs: café",
            "traffic differs: " + "x" * supervisor.MAX_LINE,
        ):
            accepted = supervisor.console_failure("applied", reason)
            self.assertFalse(accepted)

    def test_only_a_pending_console_goal_can_fail_validation(self):
        failed = "print('console failed', flush=True)\n"
        identified = replace_once(READY, "ready", "identified")
        launcher = replace_once(LAUNCHER, "ready", "identified")

        for fault, source in (
            ("before verified", failed + CLOSED),
            ("after identified", identified + failed + CLOSED),
        ):
            with self.subTest(fault=fault):
                result = self.console_run(source, launcher=launcher)
                self.assertEqual(result.disposal, "unconfirmed")

    def test_console_requires_grant_and_excludes_faults(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        invalid = {
            "missing grant": dict(console="identified"),
            "first boot goal": dict(console="ready", **DISK_GRANT),
            "null goal": dict(console=None, **DISK_GRANT),
            "wiring fault": dict(
                console="authenticated", fault="swap", **DISK_GRANT
            ),
        }

        for fault, options in invalid.items():
            with (
                self.subTest(fault=fault),
                patch.object(chr_image, "open_disk") as open_disk,
                patch.object(supervisor, "_command") as command,
            ):
                result = supervisor.supervise(
                    reader, writer, **options
                )
                open_disk.assert_not_called()
                command.assert_not_called()
                self.assertTrue(result.error)
                self.assertEqual(result.disposal, "not started")

    def exercise(
        self, source, fault="", launcher=LAUNCHER, **options,
    ):
        relay = subprocess.Popen(
            [*PYTHON, launcher],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env={},
        )
        self.addCleanup(self.reap, relay)
        with patch.object(supervisor, "_command") as command:
            command.return_value = [*PYTHON, source]
            return supervisor.supervise(
                relay.stdout.fileno(),
                relay.stdin.fileno(),
                fault,
                **options,
            )

    def reap(self, relay):
        relay.kill()
        relay.wait(timeout=supervisor.REAP_SECONDS)
        relay.stdin.close()
        relay.stdout.close()

    @patch.object(supervisor, "CONSOLE_SECONDS", 0)
    def test_require_the_whole_exchange(self):
        result = self.exercise(WORKER + READY + CLOSED)

        self.assertEqual(result.reason, "stop")
        self.assertEqual(result.last, "ready")
        self.assertEqual(result.exit_code, 0)
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)

    def test_ready_before_verification(self):
        early = "print('ready', flush=True)\n"

        result = self.exercise(WORKER + early + CLOSED)

        self.assertIn("ready", result.error)
        self.assertEqual(result.last, "creating")

    def test_cannot_repeat_continue_after_ready(self):
        repeat = replace_once(LAUNCHER, "'stop'", "'continue'")

        result = self.exercise(
            WORKER + READY + CLOSED, launcher=repeat
        )

        self.assertIn("launcher request", result.error)

    def test_interruption_before_continue(self):
        cancel = """
import sys
print('creating', flush=True)
assert sys.stdin.read() == ''
"""
        lost = "import sys\nassert sys.stdin.readline()"

        result = self.exercise(cancel + CLOSED, launcher=lost)

        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "creating")
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)

    def test_interruption_after_ready(self):
        lost = replace_once(
            LAUNCHER, "print('stop', flush=True)", "break"
        )

        result = self.exercise(WORKER + READY + CLOSED, launcher=lost)

        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "ready")
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)

    def test_loss_before_boot(self):
        lost = replace_once(
            LAUNCHER, "print('boot', flush=True)", "break"
        )
        wait = "assert sys.stdin.read() == ''\n"

        result = self.exercise(
            WORKER + VERIFIED + wait + CLOSED, launcher=lost
        )

        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "verified")
        self.assertFalse(result.error)
        self.assertEqual(result.disposal, "confirmed")

    def test_loss_between_continue_and_verified(self):
        # The relay writes continue and exits. The worker waits
        # for EOF before announcing the outstanding checkpoint.
        lost = "assert input() == 'creating'\nprint('continue')"
        wait = "assert sys.stdin.read() == ''\n"

        result = self.exercise(
            WORKER + wait + VERIFIED + CLOSED, launcher=lost
        )

        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "verified")
        self.assertFalse(result.error)
        self.assertEqual(result.disposal, "confirmed")

    def test_deadline_during_verification(self):
        # Complete the pending event only once cancellation arrives.
        partial = """
os.write(1, b'veri')
assert sys.stdin.read() == ''
print('fied', flush=True)
"""
        with patch.object(supervisor, "RUN_SECONDS", 0.5):
            result = self.exercise(WORKER + partial + CLOSED)

        self.assertEqual(result.reason, "deadline")
        self.assertEqual(result.last, "verified")
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)
        self.assertEqual(result.disposal, "confirmed")

    def test_ready_after_deadline_only_confirms_disposal(self):
        late = VERIFIED + """
assert sys.stdin.readline() == 'boot\\n'
assert sys.stdin.read() == ''
print('ready', flush=True)
"""
        with patch.object(supervisor, "RUN_SECONDS", 0.5):
            result = self.exercise(WORKER + late + CLOSED)

        self.assertEqual(result.reason, "deadline")
        self.assertEqual(result.last, "verified")
        self.assertEqual(result.disposal, "confirmed")
        self.assertFalse(result.cleanup_error)

    def test_incomplete_grant_cannot_select_either_boot_mode(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)
        for field, value in DISK_GRANT.items():
            with (
                self.subTest(field=field),
                patch.object(chr_image, "open_disk") as open_disk,
                patch.object(supervisor, "_command") as command,
                patch.object(subprocess, "Popen") as launch,
            ):
                result = supervisor.supervise(
                    reader, writer, **{field: value}
                )

                open_disk.assert_not_called()
                command.assert_not_called()
                launch.assert_not_called()
                self.assertIn("CHR disk grant", result.error)
                self.assertEqual(result.disposal, "not started")

    def test_bad_image_never_starts_the_sandbox(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        for error in (
            FileNotFoundError("Missing CHR image"),
            ValueError("Invalid CHR image"),
        ):
            with (
                self.subTest(error=error),
                patch.object(
                    chr_image, "open_disk", side_effect=error
                ),
                patch.object(subprocess, "Popen") as launch,
            ):
                result = supervisor.supervise(
                    reader, writer, **DISK_GRANT
                )

                launch.assert_not_called()
                self.assertIn(str(error), result.error)
                self.assertEqual(result.disposal, "not started")
                evidence = json.dumps(asdict(result))
                self.assertEqual(read_result(evidence), result)

    def test_sandbox_gets_only_the_granted_descriptors(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        for goal in ("", "authenticated", "identified", "applied"):
            with (
                self.subTest(goal=goal),
                TemporaryFile() as disk,
                TemporaryFile() as tofu,
                TemporaryFile() as source,
                patch.object(sandbox, "open_plan_mounts") as prepare,
                patch.object(
                    chr_image, "open_disk", return_value=disk
                ),
                patch.object(sandbox, "command") as command,
                patch.object(subprocess, "Popen") as launch,
            ):
                descriptor = disk.fileno()
                mounts = ()
                expected = (descriptor,)
                if goal == "applied":
                    mounts = [
                        ("--ro-bind-fd", tofu.fileno(), "/tofu"),
                        ("--ro-bind-data", source.fileno(), "/input"),
                    ]
                    prepare.return_value = mounts
                    expected += (tofu.fileno(), source.fileno())
                command.return_value = ["/usr/bin/bwrap"]
                launch.side_effect = OSError("Uncertain launch")

                result = supervisor.supervise(
                    reader, writer, console=goal, **DISK_GRANT
                )
                command.assert_called_once_with(
                    ANY, "", disk_fd=descriptor, console=goal,
                    mounts=mounts,
                )
                options = launch.call_args.kwargs
                self.assertEqual(options["pass_fds"], expected)
                self.assertTrue(options["close_fds"])
                self.assertTrue(disk.closed)
                self.assertEqual(result.disposal, "unconfirmed")
                self.assertEqual(
                    result.error, "OSError: Uncertain launch"
                )

    @patch.object(supervisor, "CONSOLE_SECONDS", 0)
    def test_only_the_child_keeps_the_granted_disk(self):
        monitor = supervisor._monitor
        with (
            TemporaryFile() as disk,
            patch.object(chr_image, "open_disk") as open_disk,
        ):
            open_disk.return_value = disk
            descriptor = disk.fileno()
            disk.write(b"copy")
            disk.seek(0)
            check = f"assert os.read({descriptor}, 4) == b'copy'\n"

            def observe(*args):
                self.assertTrue(disk.closed)
                return monitor(*args)

            with patch.object(supervisor, "_monitor", observe):
                result = self.exercise(
                    WORKER + check + READY + CLOSED,
                    **DISK_GRANT,
                )

            open_disk.assert_called_once_with(
                Path("/grant"), (17, 93)
            )
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.disposal, "confirmed")

    def test_chr_cancel_does_not_require_or_invent_ready(self):
        for late in ("", "print('ready')\n"):
            with (
                self.subTest(late=late),
                TemporaryFile() as disk,
                patch.object(
                    chr_image, "open_disk", return_value=disk
                ),
                patch.object(supervisor, "RUN_SECONDS", 0.5),
            ):
                result = self.exercise(
                    WORKER + WAIT_FOR_CANCEL + late + CLOSED,
                    **DISK_GRANT,
                )

                self.assertEqual(result.reason, "deadline")
                self.assertEqual(result.last, "verified")
                self.assertEqual(result.exit_code, 0)
                self.assertEqual(result.disposal, "confirmed")
                self.assertFalse(result.error)
                evidence = json.dumps(asdict(result))
                self.assertEqual(read_result(evidence), result)

    def test_chr_loss_before_prompt_confirms_disposal_only(self):
        result = supervisor.Result(
            last="verified", reason="launcher lost", exit_code=0,
        )
        state = supervisor.Pending(event="ready", is_chr_guest=True)

        supervisor._verify_cleanup(result, b"closed\n", state)
        self.assertEqual(result.last, "verified")
        self.assertEqual(result.disposal, "confirmed")
        evidence = json.dumps(asdict(result))
        self.assertEqual(read_result(evidence), result)

    def test_cancelled_goal_rejects_extra_output_privately(self):
        goals = ("ready", *supervisor.CONSOLE_FAILURES)
        for goal in goals:
            with self.subTest(goal=goal):
                result = supervisor.Result(
                    last="verified", reason="deadline", exit_code=0
                )
                state = supervisor.Pending(
                    event=goal, is_chr_guest=True, goal=goal
                )
                # Even a valid detail must stay out of an error about
                # unexpected extra output during cancellation.
                output = b"traffic differs: private\nextra\nclosed\n"
                with self.assertRaises(ValueError) as error:
                    supervisor._verify_cleanup(result, output, state)
                self.assertNotIn("private", str(error.exception))
                self.assertEqual(result.disposal, "unconfirmed")

    def test_chr_loss_rejects_incomplete_or_extra_evidence(self):
        for event, output, status in (
            ("creating", b"closed\n", 0),
            ("verified", b"closed\n", 0),
            ("ready", b"closed\n", 1),
            ("ready", b"ready\n", 0),
            ("ready", b"ready\nready\nclosed\n", 0),
            ("ready", b"closed\nextra", 0),
        ):
            with self.subTest(
                event=event, output=output, status=status
            ):
                result = supervisor.Result(
                    reason="launcher lost", exit_code=status,
                )
                state = supervisor.Pending(
                    event=event, is_chr_guest=True
                )

                with self.assertRaises(ValueError):
                    supervisor._verify_cleanup(result, output, state)
                self.assertEqual(result.disposal, "unconfirmed")

    def test_chr_closed_needs_cancellation_to_replace_ready(self):
        result = supervisor.Result(last="verified", exit_code=0)
        state = supervisor.Pending(event="ready", is_chr_guest=True)

        with self.assertRaises(ValueError):
            supervisor._verify_cleanup(result, b"closed\n", state)
        self.assertEqual(result.disposal, "unconfirmed")

    def test_chr_warning_preserves_the_cleanup_result(self):
        bad_exit = "Expected closed and exit zero"

        for end, disposal, cleanup_error in (
            (CLOSED, "confirmed", ""),
            ("sys.exit(1)", "unconfirmed", bad_exit),
        ):
            with (
                self.subTest(disposal=disposal),
                TemporaryFile() as disk,
                patch.object(
                    chr_image, "open_disk", return_value=disk
                ),
            ):
                source = WORKER + READY + WARNING + end

                result = self.exercise(source, **DISK_GRANT)
                self.assertEqual(result.error, "CHR worker failed")
                self.assertEqual(result.cleanup_error, cleanup_error)
                self.assertEqual(result.disposal, disposal)
                self.assertNotIn("private text", str(result))

    def test_chr_diagnostics_and_unknown_events_stay_private(self):
        source = """
import sys
print("unexpected text", flush=True)
print("diagnostic text", file=sys.stderr)
"""
        with (
            TemporaryFile() as disk,
            patch.object(chr_image, "open_disk", return_value=disk),
        ):
            result = self.exercise(source, **DISK_GRANT)

        self.assertTrue(result.error)
        self.assertNotIn("unexpected text", str(result))
        self.assertNotIn("diagnostic text", str(result))
        self.assertEqual(result.disposal, "unconfirmed")

    def test_diskless_cancel_still_requires_pending_ready(self):
        with patch.object(supervisor, "RUN_SECONDS", 0.5):
            result = self.exercise(WORKER + WAIT_FOR_CANCEL + CLOSED)

        self.assertEqual(result.reason, "deadline")
        self.assertEqual(result.last, "verified")
        self.assertEqual(result.disposal, "unconfirmed")
        self.assertIn("ready", result.cleanup_error)

    def test_cancellation_finishes_only_the_pending_refusal(self):
        lost = "assert input() == 'creating'\nprint('continue')"
        wait = WORKER + "assert sys.stdin.read() == ''\n"
        for fault in ("swap", "extra-link"):
            with self.subTest(fault=fault):
                event = f"refused {fault}"
                source = wait + f"print('{event}')\nsys.exit(1)"

                result = self.exercise(source, fault, lost)
                self.assertEqual(result.reason, "launcher lost")
                self.assertEqual(result.last, event)
                self.assertEqual(result.disposal, "confirmed")
                evidence = json.dumps(asdict(result))
                self.assertEqual(read_result(evidence), result)

    def test_deadline_during_refusal(self):
        source = WORKER + "assert sys.stdin.read() == ''\n"
        source += "print('refused swap')\nsys.exit(1)"
        with patch.object(supervisor, "RUN_SECONDS", 0.5):
            result = self.exercise(source, "swap")

        self.assertEqual(result.reason, "deadline")
        self.assertEqual(result.last, "refused swap")
        self.assertEqual(result.disposal, "confirmed")

    def test_cancellation_rejects_bad_refusal_evidence(self):
        lost = "assert input() == 'creating'\nprint('continue')"
        wait = WORKER + "assert sys.stdin.read() == ''\n"
        for output, code in (
            ("refused extra-link", 1),
            ("refused swap\nclosed", 1),
            ("refused swap", 0),
            ("refused swap", 137),
        ):
            with self.subTest(output=output, code=code):
                source = wait + f"print({output!r})\nsys.exit({code})"

                result = self.exercise(source, "swap", lost)
                self.assertEqual(result.reason, "launcher lost")
                self.assertEqual(result.disposal, "unconfirmed")

    def test_unrequested_ready_during_cancellation(self):
        lost = replace_once(
            LAUNCHER, "print('boot', flush=True)", "break"
        )
        unexpected = "assert not sys.stdin.read()\nprint('ready')\n"
        result = self.exercise(
            WORKER + VERIFIED + unexpected + CLOSED, launcher=lost
        )

        self.assertEqual(result.reason, "launcher lost")
        self.assertTrue(result.cleanup_error)
        self.assertEqual(result.disposal, "unconfirmed")

    def test_keep_the_startup_error_if_cleanup_also_fails(self):
        result = self.exercise(
            "import sys\n"
            "sys.exit('KVM unavailable')"
        )

        self.assertIn("KVM unavailable", result.error)
        self.assertTrue(result.cleanup_error)

    def test_missing_sandbox_reports_the_prerequisite(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, reader)
        self.addCleanup(os.close, writer)

        with patch.object(supervisor, "_command") as command:
            command.side_effect = FileNotFoundError("Missing bwrap")
            result = supervisor.supervise(reader, writer)

        self.assertIn("Missing bwrap", result.error)
        self.assertEqual(result.disposal, "not started")
        self.assertEqual(result.last, "starting")
        self.assertIsNone(result.exit_code)

    def test_no_receipt_even_on_clean_exit(self):
        result = self.exercise(WORKER + READY)

        self.assertEqual(result.reason, "stop")
        self.assertEqual(result.exit_code, 0)
        self.assertIn("closed", result.cleanup_error)

    def test_receipt_without_pipe_closure(self):
        reader, writer = os.pipe()
        self.addCleanup(os.close, writer)
        with os.fdopen(reader, "rb", buffering=0) as stream:
            os.write(writer, b"closed\n")

            with self.assertRaisesRegex(ValueError, "still open"):
                supervisor._read_to_eof(stream)

    def test_refusal_after_verification_is_too_late(self):
        late = (
            "print('verified', flush=True)\n"
            "print('refused swap', flush=True)\n"
            "sys.exit(1)"
        )

        result = self.exercise(WORKER + late, "swap")

        self.assertIn("verified", result.error)
        self.assertEqual(result.last, "creating")

    def test_partial_output_after_ready_is_not_ignored(self):
        partial = VERIFIED + """
assert sys.stdin.readline() == 'boot\\n'
os.write(1, b'ready\\nextra')
assert sys.stdin.read() == ''
"""
        result = self.exercise(WORKER + partial + CLOSED)

        self.assertTrue(result.error or result.cleanup_error)

    def test_only_the_requested_refusal_counts(self):
        refused = "print('refused swap', flush=True)\nsys.exit(1)"

        result = self.exercise(WORKER + refused, "swap")
        self.assertEqual(result.reason, "refused swap")
        self.assertEqual(result.exit_code, 1)
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)

        wrong = self.exercise(WORKER + refused, "extra-link")
        self.assertIn("refused swap", wrong.error)

    def test_refusal_requires_exit_one(self):
        for fault in ("swap", "extra-link"):
            reason = f"refused {fault}"
            refused = f"print('{reason}', flush=True)\n"
            for code in (0, 2, 137):
                with self.subTest(fault=fault, exit_code=code):
                    source = WORKER + refused + f"sys.exit({code})"

                    result = self.exercise(source, fault)
                    self.assertEqual(result.reason, reason)
                    self.assertEqual(result.exit_code, code)
                    self.assertIn("refusal", result.error)

    def test_reap_timeout_keeps_the_sandbox_command_private(self):
        command = ["/usr/bin/bwrap", "0123456789abcdef"]

        def wait(*, timeout):
            raise subprocess.TimeoutExpired(command, timeout)

        worker = Mock()
        worker.wait.side_effect = wait
        result = supervisor.Result()

        supervisor._dispose(worker, result, supervisor.Pending())
        worker.assert_has_calls([
            call.wait(timeout=supervisor.CLOSE_SECONDS),
            call.kill(),
            call.wait(timeout=supervisor.REAP_SECONDS),
        ])
        self.assertEqual(result.cleanup_error, "Worker reap timeout")
        self.assertEqual(result.disposal, "unconfirmed")
        for argument in command:
            self.assertNotIn(argument, str(result))

    def test_partial_line_cannot_hold_up_cleanup(self):
        stall = "os.write(1, b'verifi')\ntime.sleep(10)"
        with (
            patch.object(supervisor, "RUN_SECONDS", 0.5),
            patch.object(supervisor, "CLOSE_SECONDS", 0.2),
        ):
            result = self.exercise(WORKER + stall)

        self.assertEqual(result.reason, "deadline")
        self.assertIn("timeout", result.cleanup_error)
        self.assertEqual(result.exit_code, -signal.SIGKILL)
