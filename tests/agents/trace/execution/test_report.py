import json
from pathlib import Path

from tests.agents.trace.fixtures.activity import ActivityTrial
from tests.agents.trace.fixtures.trial import EXCLUDED


EXAMPLE = Path(__file__).parents[1] / "fixtures" / "activity.json"


class ActivityTests(ActivityTrial):
    def test_round_trip(self):
        """Activity - Render all selected evidence without sources"""
        report = self.accepted()
        self.assertEqual(report, json.loads(EXAMPLE.read_bytes()))

        self.source.rename(self.directory / "offline-source")
        self.lead.rename(self.directory / "offline-lead")
        self.environment["PATH"] = str(self.directory)
        target = self.directory / "report.html"
        result = self.run_trace("render", self.output, target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(EXCLUDED, target.read_text())
