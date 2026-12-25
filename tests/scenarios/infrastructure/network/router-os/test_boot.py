from execution.steps import Scenario
from tests.scenarios.tools.lab.lifetime import rehearse


class BootTests(Scenario):
    def check_disposal(self, result, reason):
        self.assertEqual(result.last, "ready")
        self.assertEqual(result.reason, reason)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.disposal, "confirmed")

    def test_launcher_loss(self):
        """RouterOS CHR - Lose the launcher at the login prompt"""
        self.require_scenarios()
        with self.step("Kill the relay at ready and confirm cleanup"):
            result = rehearse(self, chr_boot=True, interrupt="ready")
            self.check_disposal(result, "launcher lost")

    def test_normal_shutdown(self):
        """RouterOS CHR - Stop a fresh guest at the login prompt"""
        self.require_scenarios()
        with self.step("Request a stop at ready and confirm cleanup"):
            result = rehearse(self, chr_boot=True)
            self.check_disposal(result, "stop")
