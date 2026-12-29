from execution.steps import Scenario
from tests.scenarios.tools.lab.lifetime import rehearse


class PlanTests(Scenario):
    def test_first_run(self):
        """RouterOS CHR - Plan, then refuse a wrong certificate"""
        self.require_scenarios()

        with self.step("Check the plan and a wrong certificate"):
            result = rehearse(self, console="planned")
            self.assertEqual(result.last, "planned")
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.disposal, "confirmed")
