from unittest import TestCase

from tests.agents.trace.views.documents.page import (
    activity_report,
    view,
)
from tools.agents.trace.views.documents.page import render_report


class AgentsTests(TestCase):
    def setUp(self):
        self.report, self.records = activity_report()

    def test_metadata(self):
        """Agents - Separate sources and unattributed usage"""
        reviewer = self.report["sessions"][1]
        self.records["context"]["turn"]["model"] = "beta"

        agents = view(render_report(self.report), "agents")
        for value in (
            "Requested",
            "Configured",
            "Observed turn",
            "Unknown",
            "beta",
            "Unattributed",
            "20 tokens",
            reviewer["requested"]["basis"],
            reviewer["configured"]["basis"],
            reviewer["mapping"],
            reviewer["coverage"],
            self.records["sample"]["usage"]["reason"],
            self.records["sample"]["usage"]["basis"],
        ):
            self.assertIn(value, agents)
        self.assertNotIn("120 tokens", agents)

    def test_turn_provenance(self):
        """Uncertain turn - Keep provenance beside the model"""
        self.records["context"]["provenance"] = "uncertain"

        agents = view(render_report(self.report), "agents")
        turn = agents.split("Observed turn</dt>")[1].split("</dl>")[0]
        self.assertIn("Source line 3", turn)
        self.assertIn("uncertain", turn)
