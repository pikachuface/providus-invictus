from unittest import TestCase

from tests.agents.trace.views.documents.page import (
    activity_report,
    view,
)
from tools.agents.trace.views.documents.page import render_report


class InstructionsTests(TestCase):
    def setUp(self):
        self.report, self.records = activity_report()

    def test_brief(self):
        """Instructions - Keep each focus and one full brief"""
        prefix = "A repeated convention. " * 5000
        brief = self.records["brief"]
        brief["text"] = prefix + brief["focus"]

        html = render_report(self.report)
        instructions = view(html, "instructions")
        for value in (
            "Received prompt",
            "Historical brief",
            "shipping.py",
            self.report["base"],
            brief["focus"],
        ):
            self.assertIn(value, instructions)
        self.assertIn('data-source="source-6"', instructions)
        self.assertEqual(html.count(prefix), 1)
        self.assertIn(prefix + "<mark>return 1</mark>", html)

    def test_dual_purpose(self):
        """Instruction and check - Retain both classifications"""
        self.records["check"]["instruction"] = "sent"

        html = render_report(self.report)
        for name in ("activity", "instructions"):
            page = view(html, name)
            label = "Sent assignment · Reviewer conclusion"
            self.assertIn(label, page)

    def test_repeated_prompts(self):
        """Same recipient - Distinguish prompts in the index"""
        self.records["request"].update(
            observed="user message", instruction="received"
        )

        html = render_report(self.report)
        index = html.split('id="instructions-list"')[1]
        menu = index.split("</div>")[0]
        self.assertEqual(menu.count("Received prompt"), 2)
        self.assertIn("line 2", menu)
        self.assertIn("line 4", menu)

    def test_omissions(self):
        """Missing assignment - Identify the gap without a locator"""
        self.records["advice"].update(
            observed=None,
            disclosure="unavailable",
            text="",
            line=None,
            timestamp=None,
            text_sha256=None,
        )

        html = render_report(self.report)
        instructions = view(html, "instructions")
        for label in (
            "Sent assignment",
            "Source line unavailable",
            "Time unknown",
            "No permitted text available.",
        ):
            self.assertIn(label, instructions)
        self.assertNotIn("line None", instructions)
