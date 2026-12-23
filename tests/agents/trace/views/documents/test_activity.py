from unittest import TestCase

from tests.agents.trace.views.documents.page import (
    activity_report,
    view,
)
from tools.agents.trace.views.documents.page import render_report


class ActivityTests(TestCase):
    def setUp(self):
        self.report, self.records = activity_report()

    def test_order_and_checks(self):
        """Activity - Qualify replay and a successful empty run"""
        output = self.records["run"]
        output["provenance"] = "reconstructed"
        output["check"].update(command="run <tests>", gaps="No suite")

        activity = view(render_report(self.report), "activity")
        for label in (
            "Replay position 6",
            self.records["check"]["order"]["basis"],
            "Observed output",
            "Reviewer conclusion",
            "Working tree after the edit",
            "run &lt;tests&gt;",
            "parcel count",
            "Exited successfully.",
            "No suite",
            "No test coverage",
        ):
            self.assertIn(label, activity)
