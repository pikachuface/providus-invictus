import json
import subprocess
import sys
import unittest
from dataclasses import asdict
from threading import Lock
from unittest.mock import Mock, patch

from tools.lab.execution import lifetime
from tools.lab.execution.supervisor import Result


PYTHON = [sys.executable, "-ISB", "-c"]
WAIT = "import sys\nsys.stdin.read()"
# Only a launcher EOF can release this supervisor's result.
OBSERVE = """
import sys
assert sys.stdin.read() == ''
print(sys.argv[1], file=sys.stderr)
"""


def child(program, *args, **pipes):
    return subprocess.Popen(
        [*PYTHON, program, *args],
        env={},
        start_new_session=True,
        **pipes,
    )


class LifetimeTests(unittest.TestCase):
    def setUp(self):
        guard = patch.object(lifetime, "_guard", Lock())
        guard.start()
        self.addCleanup(guard.stop)
        self.starts = 0

    def launch(self):
        self.starts += 1
        self.launcher = child(
            WAIT, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        )
        return self.launcher

    def monitor(self, pipe):
        self.supervisor = child(
            OBSERVE, self.evidence, stdin=pipe, stderr=subprocess.PIPE
        )
        return self.supervisor

    def test_console_budget_reaches_driver_and_final_wait(self):
        for goal, seconds in (("", 20), ("identified", 50)):
            result = Result(
                last=goal or "ready",
                reason="stop",
                exit_code=0,
                disposal="confirmed",
            )
            supervisor = Mock(returncode=0)
            data = json.dumps(asdict(result))
            supervisor.communicate.return_value = None, data
            drive = Mock()
            relay = Mock()
            with (
                self.subTest(goal=goal),
                patch.object(lifetime, "monotonic", return_value=0),
            ):
                actual = lifetime.run(
                    lambda: relay, lambda pipe: supervisor, drive,
                    console=goal,
                )

                self.assertEqual(actual, result)
                drive.assert_called_once_with(
                    relay, supervisor, seconds
                )
                supervisor.communicate.assert_called_once_with(
                    timeout=seconds
                )

    def test_only_the_requested_console_goal_can_finish(self):
        for last, reason in (
            ("ready", "stop"),
            ("authenticated", "launcher lost"),
            ("verified", "console failed"),
            ("private text", "stop"),
            ("refused swap", "refused swap"),
        ):
            result = Result(
                last=last,
                reason=reason,
                exit_code=1 if last == "refused swap" else 0,
                disposal="confirmed",
            )
            with self.subTest(last=last, reason=reason):
                evidence = json.dumps(asdict(result))
                with self.assertRaises(RuntimeError) as caught:
                    lifetime.read_result(
                        evidence, console="identified"
                    )
                message = str(caught.exception)
                self.assertNotIn("private text", message)

    def test_console_failure_allows_retry_only_after_cleanup(self):
        result = Result(
            last="verified",
            reason="console failed",
            error="console failed",
            exit_code=0,
            disposal="confirmed",
        )
        self.evidence = json.dumps(asdict(result))
        with self.assertRaisesRegex(RuntimeError, "console failed"):
            lifetime.run(
                self.launch, self.monitor, Mock(),
                console="identified",
            )
        lifetime.require_available()

        result.cleanup_error = "private text"
        self.evidence = json.dumps(asdict(result))
        with self.assertRaises(RuntimeError) as caught:
            lifetime.run(
                self.launch, self.monitor, Mock(),
                console="identified",
            )
        self.assertNotIn("private text", str(caught.exception))
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            lifetime.require_available()

    def interrupt(self, original, **changes):
        result = Result(
            last="creating",
            reason="launcher lost",
            exit_code=0,
            disposal="confirmed",
        )
        self.evidence = json.dumps({**asdict(result), **changes})
        drive = Mock(side_effect=original)
        expected = (type(original), RuntimeError)
        with self.assertRaises(expected) as caught:
            lifetime.run(self.launch, self.monitor, drive)

        self.assertEqual(self.launcher.returncode, 0)
        self.assertEqual(self.supervisor.returncode, 0)
        return caught.exception

    def test_interrupt_reaps_both_children_and_allows_restart(self):
        sentinel = child(WAIT, stdin=subprocess.PIPE)
        try:
            for last in ("creating", "ready"):
                for error in (KeyboardInterrupt(), ValueError()):
                    with self.subTest(last=last, error=type(error)):
                        failure = self.interrupt(error, last=last)
                        self.assertIs(failure, error)
                        self.assertIsNone(failure.__cause__)
                        self.assertIsNone(sentinel.poll())
        finally:
            lifetime.close_launcher(sentinel)
        self.assertEqual(sentinel.returncode, 0)
        self.assertEqual(self.starts, 4)

    def assert_blocked(self):
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            lifetime.run(self.launch, self.monitor, Mock())
        self.assertEqual(self.starts, 1)

    def test_missing_exit_after_creation_blocks_retries(self):
        original = KeyboardInterrupt()
        failure = self.interrupt(original, exit_code=None)

        self.assertIs(failure, original)
        self.assertIsInstance(failure.__cause__, RuntimeError)
        self.assert_blocked()

    def test_interrupt_after_reap_keeps_evidence_failure(self):
        self.evidence = "malformed"
        original = KeyboardInterrupt()
        close = lifetime.close_launcher

        def interrupt_after_reap(relay):
            close(relay)
            raise original

        with (
            patch.object(
                lifetime, "close_launcher", interrupt_after_reap
            ),
            self.assertRaises(KeyboardInterrupt) as caught,
        ):
            lifetime.run(self.launch, self.monitor, Mock())

        self.assertIs(caught.exception, original)
        self.assertIsInstance(original.__cause__, RuntimeError)
        self.assertIn("malformed evidence", str(original.__cause__))
        self.assertEqual(self.launcher.returncode, 0)
        self.assertEqual(self.supervisor.returncode, 0)
        self.assert_blocked()

    def test_cleanup_error_preserves_checkpoint_error(self):
        failure = self.interrupt(
            RuntimeError("Expected verified"),
            cleanup_error="worker still running",
        )

        self.assertIn("Expected verified", str(failure))
        self.assertIn("worker still running", str(failure))
        self.assert_blocked()

    def test_bad_evidence_and_checkpoint_both_reach_the_report(self):
        self.evidence = "malformed"
        drive = Mock(side_effect=RuntimeError("Expected verified"))

        with self.assertRaises(RuntimeError) as caught:
            lifetime.run(self.launch, self.monitor, drive)

        self.assertIn("Expected verified", str(caught.exception))
        self.assertIn("malformed evidence", str(caught.exception))
        self.assert_blocked()

    def test_duplicate_field_cannot_hide_a_cleanup_error(self):
        result = Result(
            last="ready",
            reason="stop",
            exit_code=0,
            disposal="confirmed",
        )
        duplicate = '{"cleanup_error":"worker alive",'
        self.evidence = duplicate + json.dumps(asdict(result))[1:]

        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            lifetime.run(self.launch, self.monitor, Mock())
        self.assert_blocked()

    def test_malformed_evidence_blocks_retries(self):
        self.evidence = "{}"

        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            lifetime.run(self.launch, self.monitor, Mock())
        self.assert_blocked()

    def test_dead_supervisor_blocks_retries(self):
        self.evidence = ""
        with patch(__name__ + ".OBSERVE", "raise SystemExit(1)"):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                lifetime.run(self.launch, self.monitor, Mock())

        self.assert_blocked()

    def test_supervisor_timeout_blocks_retries(self):
        self.evidence = ""
        stall = "import time\ntime.sleep(5)"
        with (
            patch(__name__ + ".OBSERVE", stall),
            patch.object(lifetime, "TOTAL_SECONDS", 0.2),
            self.assertRaisesRegex(RuntimeError, "timeout"),
        ):
            lifetime.run(self.launch, self.monitor, Mock())

        self.assertIsNotNone(self.supervisor.returncode)
        self.assert_blocked()

    def test_proven_preflight_failure_allows_retry(self):
        failure = self.interrupt(
            ValueError("checkpoint failed"),
            last="starting",
            reason="",
            exit_code=None,
            error="missing prerequisite",
            disposal="not started",
        )

        self.assertIn("missing prerequisite", str(failure))
        original = KeyboardInterrupt()
        self.assertIs(self.interrupt(original), original)
