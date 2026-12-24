import json
import os
import signal
import subprocess
import sys
import unittest
from dataclasses import asdict
from unittest.mock import patch

from tools.lab.execution import supervisor
from tools.lab.execution.lifetime import read_result


PYTHON = [sys.executable, "-I", "-B", "-S", "-c"]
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
CLOSED = """
print('closed', flush=True)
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


class SupervisorTests(unittest.TestCase):
    def exercise(self, source, fault="", launcher=LAUNCHER):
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
            )

    def reap(self, relay):
        relay.kill()
        relay.wait(timeout=supervisor.REAP_SECONDS)
        relay.stdin.close()
        relay.stdout.close()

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
        repeat = LAUNCHER.replace("'stop'", "'continue'")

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
        lost = LAUNCHER.replace("print('stop', flush=True)", "break")

        result = self.exercise(WORKER + READY + CLOSED, launcher=lost)

        self.assertEqual(result.reason, "launcher lost")
        self.assertEqual(result.last, "ready")
        self.assertFalse(result.error)
        self.assertFalse(result.cleanup_error)

    def test_loss_before_boot(self):
        lost = LAUNCHER.replace("print('boot', flush=True)", "break")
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
        lost = LAUNCHER.replace("print('boot', flush=True)", "break")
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
