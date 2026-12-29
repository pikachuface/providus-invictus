from execution.steps import Scenario
from tests.scenarios.tools.lab.lifetime import rehearse


class ConsoleTests(Scenario):
    def check_disposal(self, result, goal, reason):
        self.assertEqual(result.last, goal)
        self.assertEqual(result.reason, reason)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.disposal, "confirmed")

    def test_authentication(self):
        """RouterOS CHR - Prove login with a fresh console command"""
        self.require_scenarios()

        with self.step("Kill the relay after login and verify exit"):
            result = rehearse(
                self,
                console="authenticated",
                interrupt="authenticated",
            )
            self.check_disposal(
                result, "authenticated", "launcher lost"
            )

    def test_interfaces(self):
        """RouterOS CHR - Match nine roles and the WAN DHCP client"""
        self.require_scenarios()

        with self.step("Stop a fresh guest after checking all roles"):
            result = rehearse(self, console="identified")
            self.check_disposal(result, "identified", "stop")
