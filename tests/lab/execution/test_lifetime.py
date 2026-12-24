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

    def interrupt(self, original, **changes):
        result = Result(
            last="creating",
            reason="launcher lost",
            exit_code=0,
            disposal="confirmed",
        )
        self.evidence = json.dumps({**asdict(result), **changes})
        drive = Mock(side_effect=original)
        with self.assertRaises(type(original)) as caught:
            lifetime.run(self.launch, self.monitor, drive)

        self.assertIs(caught.exception, original)
        self.assertEqual(self.launcher.returncode, 0)
        self.assertEqual(self.supervisor.returncode, 0)
        return caught.exception.__cause__

    def test_interrupt_reaps_both_children_and_allows_restart(self):
        sentinel = child(WAIT, stdin=subprocess.PIPE)
        try:
            for last in ("creating", "ready"):
                for error in (KeyboardInterrupt(), ValueError()):
                    with self.subTest(last=last, error=type(error)):
                        failure = self.interrupt(error, last=last)
                        self.assertIsNone(failure)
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
        failure = self.interrupt(KeyboardInterrupt(), exit_code=None)

        self.assertIsInstance(failure, RuntimeError)
        self.assert_blocked()

    def test_cleanup_error_preserves_checkpoint_error(self):
        failure = self.interrupt(
            ValueError("checkpoint failed"),
            cleanup_error="worker still running",
        )

        self.assertIn("worker still running", str(failure))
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
        self.assertIsNone(self.interrupt(KeyboardInterrupt()))
