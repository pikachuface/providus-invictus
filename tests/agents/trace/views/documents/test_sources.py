from unittest import TestCase

from tests.agents.trace.views.documents.page import load_report
from tools.agents.trace.views.documents.page import render_report


class SourcesTests(TestCase):
    def setUp(self):
        self.report = load_report()
        self.request = self.report["observations"][0]

    def test_long_prompt(self):
        """Long prompt - Marks the instruction in context"""
        prefix = "Background. " * 9000
        instruction = "Use one label per parcel."
        self.request.update(
            text=prefix + instruction + " More context.",
            focus=instruction,
            disclosure="complete",
        )

        html = render_report(self.report)
        overview, _, details = html.partition("<dialog")
        self.assertIn(instruction, overview)
        self.assertIn("…Use one label per parcel.…", overview)
        self.assertNotIn(prefix, overview)
        self.assertIn(f"<mark>{instruction}</mark>", details)
        self.assertIn(prefix, details)
        self.assertIn(" More context.", details)

    def test_unavailable(self):
        """Missing source - Never invent a location or show text"""
        self.request.update(
            disclosure="unavailable", line=None, text="", focus="",
            observed=None,
        )

        html = render_report(self.report)
        self.assertIn("Observed type · unavailable", html)
        self.assertIn("No permitted text available.", html)
        self.assertNotIn("line None", html)

    def test_disclosure(self):
        """Withheld or unlinked - No text anywhere in the page"""
        marker = "Synthetic detail outside the change"
        self.request.update(
            disclosure="withheld", text=marker, focus=marker,
            observed=None,
        )
        self.report["observations"].append(
            dict(self.request, id="other", disclosure="complete")
        )

        html = render_report(self.report)
        self.assertIn("Observed type · withheld", html)
        self.assertNotIn(marker, html)

    def test_observed_type(self):
        """Descriptions - Keep the observed record type distinct"""
        types = [
            "user message",
            "assistant message",
            "exec input",
            "apply_patch input",
            "tool output",
        ]
        for observed in types:
            with self.subTest(observed=observed):
                self.request.update(
                    observed=observed, kind="Observed tool output"
                )

                html = render_report(self.report)
                overview, _, details = html.partition("<dialog")
                card = overview.split('class="card">')[1]
                dialog = details.split("</dialog>")[0]
                for view in (card, dialog):
                    self.assertIn(f"Observed type · {observed}", view)
                    self.assertIn(
                        "Case author’s description · "
                        "Observed tool output", view
                    )
