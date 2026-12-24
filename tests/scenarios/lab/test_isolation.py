from execution.steps import Scenario

from .lifetime import Child, rehearse


class IsolationTests(Scenario):
    def setUp(self):
        self.require_scenarios()
        self.sentinel = Child("import sys\nsys.stdin.read()")
        self.addCleanup(self.sentinel.close)
        self.addCleanup(self.check_sentinel)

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
            self.assertGreater(result.exit_code, 0)

    def test_swapped_handles(self):
        """Isolation - Detect two exchanged TAP descriptors"""
        with self.step("Swap descriptors without renaming links"):
            result = rehearse(self, fault="swap")
            self.assertEqual(result.reason, "refused swap")
            self.assertGreater(result.exit_code, 0)

    def interrupt(self, checkpoint):
        with self.step(f"Kill the launcher at {checkpoint}"):
            result = rehearse(self, interrupt=checkpoint)
            self.assertEqual(result.reason, "launcher lost")
            self.assertEqual(result.last, checkpoint)
            self.assertEqual(result.exit_code, 0)
        self.fresh_start()

    def test_interrupted_creation(self):
        """Cleanup - Lose the launcher with one TAP allocated"""
        self.interrupt("creating")

    def test_interrupted_guest(self):
        """Cleanup - Lose the launcher after the guest marker"""
        self.interrupt("ready")

    def test_stalled_launcher(self):
        """Deadline - Dispose even with a full progress pipe"""
        with self.step("Stop consuming progress and withhold stop"):
            result = rehearse(self, stall=True)
            self.assertEqual(result.reason, "deadline")
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.exit_code, 0)

    def test_cleanup_failure(self):
        """Evidence - Report a simulated cleanup check failure"""
        with self.step("Inject a failure after verified disposal"):
            result = rehearse(self, inject_failure=True)
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.last, "ready")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.cleanup_error, "Injected failure")
