from execution.steps import Scenario
from tests.scenarios.tools.lab.lifetime import rehearse


class ApplyTests(Scenario):
    def test_first_run(self):
        """RouterOS CHR - Apply the network and check real traffic"""
        self.require_scenarios()

        with self.step(
            "Require an empty plan, then check connections"
        ):
            result = rehearse(self, console="applied")
            self.assertEqual(result.last, "applied")
            self.assertEqual(result.reason, "stop")
            self.assertEqual(result.exit_code, 0)
            self.assertEqual(result.disposal, "confirmed")
