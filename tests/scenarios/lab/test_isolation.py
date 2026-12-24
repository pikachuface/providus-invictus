import json
from dataclasses import asdict

from execution.steps import Scenario
from tools.lab.execution.lifetime import (
    read_result,
    require_available,
)

from .lifetime import Child, rehearse


class IsolationTests(Scenario):
    def run(self, result=None):
        self.sentinel = None
        try:
            return super().run(result)
        finally:
            # unittest can bypass cleanups on KeyboardInterrupt.
            if self.sentinel is not None:
                self.finish_sentinel()

    def setUp(self):
        self.require_scenarios()
        require_available()
        self.sentinel = Child("import sys\nsys.stdin.read()")
        self.addCleanup(self.finish_sentinel)

    def finish_sentinel(self):
        try:
            self.check_sentinel()
        finally:
            self.sentinel.close()
            self.sentinel = None

    def check_sentinel(self):
        self.assertIsNone(self.sentinel.process.poll())

    def fresh_start(self):
        with self.step("Boot a fresh guest and release its handles"):
            result = rehearse(self)
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.exit_code, 0)
            self.check_sentinel()

    def test_normal_shutdown(self):
        """KVM - Verify the wiring and unique firmware marker"""
        self.fresh_start()

    def test_extra_link(self):
        """Isolation - Reject an unexpected TAP before boot"""
        with self.step("Add a second TAP to the first endpoint"):
            result = rehearse(self, fault="extra-link")
            self.assertEqual(result.reason, "refused extra-link")
            self.assertEqual(result.exit_code, 1)

    def test_swapped_handles(self):
        """Isolation - Detect two exchanged TAP descriptors"""
        with self.step("Swap descriptors without renaming links"):
            result = rehearse(self, fault="swap")
            self.assertEqual(result.reason, "refused swap")
            self.assertEqual(result.exit_code, 1)

    def interrupt(self, checkpoint):
        with self.step(f"Kill the launcher relay at {checkpoint}"):
            result = rehearse(self, interrupt=checkpoint)
            self.assertEqual(result.reason, "launcher lost")
            self.assertEqual(result.last, checkpoint)
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.disposal, "confirmed")
        self.fresh_start()

    def test_interrupted_creation(self):
        """Cleanup - Lose the launcher relay with one TAP allocated"""
        self.interrupt("creating")

    def test_interrupted_before_boot(self):
        """Cleanup - Lose the launcher relay before boot approval"""
        self.interrupt("verified")

    def test_interrupted_guest(self):
        """Cleanup - Lose the launcher relay after the guest marker"""
        self.interrupt("ready")

    def test_stalled_launcher(self):
        """Deadline - Dispose even with a full progress pipe"""
        with self.step("Block progress and withhold stop"):
            result = rehearse(self, stall=True)
            self.assertEqual(result.reason, "deadline")
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.exit_code, 0)

    def test_cleanup_failure(self):
        """Evidence - Report a simulated cleanup check failure"""
        with self.step("Verify disposal before simulating failure"):
            result = rehearse(self)
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.disposal, "confirmed")

        with self.step("Reject evidence with a cleanup error"):
            evidence = asdict(result)
            evidence["cleanup_error"] = "Injected failure"
            with self.assertRaisesRegex(RuntimeError, "Injected"):
                read_result(json.dumps(evidence).encode())
