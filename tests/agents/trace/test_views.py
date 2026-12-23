import json
from pathlib import Path
from unittest import TestCase

from tests.agents.trace.test_renderer import Page
from tools.agents.trace.renderer import render_report


def view(html, name):
    marker = f'<article id="{name}"'
    return html.partition(marker)[2].partition("</article>")[0]


class ViewTests(TestCase):
    def setUp(self):
        fixture = Path(__file__).parent / "fixtures" / "activity.json"
        self.report = json.loads(fixture.read_text("utf-8"))
        self.records = {
            r["id"]: r for r in self.report["observations"]
        }

    def test_navigation(self):
        """Views - Follow changes and evidence in both directions"""
        html = render_report(self.report)
        page = Page(html)

        self.assertEqual(len(page.ids), len(set(page.ids)))
        for link in page.links:
            self.assertTrue(link.startswith("#"))
            self.assertIn(link[1:], page.ids)
        self.assertLess(page.ids.index("change-1"),
                        page.ids.index("agents"))
        self.assertIn('href="#event-2"', view(html, "change-1"))
        self.assertIn('href="#agent-1"', view(html, "activity"))
        self.assertIn('href="#instruction-2"', view(html, "activity"))
        self.assertIn('href="#change-1"', view(html, "instructions"))
        self.assertIn('href="#event-2"', view(html, "agents"))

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
