from unittest import TestCase

from tests.agents.trace.views.documents.page import load_report
from tools.agents.trace.views.documents.page import render_report


class ChangesTests(TestCase):
    def setUp(self):
        self.report = load_report()
        self.change = self.report["changes"][0]
        self.request = self.report["observations"][0]

    def test_decision(self):
        """Opening change - Shows the decision beside the diff"""
        html = render_report(self.report)
        overview = html.split("<dialog")[0]

        for field in ("title", "path", "revision", "parent"):
            self.assertIn(self.change[field], overview)
        for link in self.change["links"]:
            self.assertIn(link["label"], overview)
            self.assertIn(link["reviewer"], overview)
            self.assertIn(link["uncertainty"], overview)
        for record in self.report["observations"]:
            self.assertIn(record["text"], overview)
        for session in self.report["sessions"]:
            self.assertIn(session["name"], overview)
            self.assertIn(session["mapping"], html)
            self.assertIn(session["coverage"], html)
        self.assertIn("return len(order.parcels)", overview)
        self.assertIn(self.report["limitations"][0], html)

    def test_session_is_not_attribution(self):
        """Received instruction - Identify the recording session"""
        advice = self.report["observations"][1]
        advice.update(session="review", kind="message received")

        html = render_report(self.report)
        card = html.split("Coordinator guidance", 1)[1]
        content = card.split("</section>")[0]
        self.assertIn("Recorded in Reviewer", content)

    def test_shared_origin(self):
        """Copies - Group links and retain individual locations"""
        link = self.change["links"][0]
        for line in (5, 6):
            key = f"copy-{line}"
            copy = dict(
                self.request, id=key, line=line, provenance="mirrored"
            )
            self.report["observations"].append(copy)
            self.change["links"].append(dict(link, observation=key))

        html = render_report(self.report)
        self.assertEqual(html.count('class="card"'), 3)
        self.assertIn("line 5", html)
        self.assertIn("line 6", html)
        self.assertIn("mirrored", html)

    def test_selected_line(self):
        """Long patch - Highlight only the selected deletion"""
        self.change.update(
            path="warehouse/" + "a" * 80 + ".py",
            side="old",
            line=81,
            diff=(
                "@@ -80,3 +15,2 @@\n"
                " unchanged\n"
                "-" + "x" * 120 + "\n"
                "-remove\n"
                "+replacement\n"
            ),
        )

        html = render_report(self.report)
        self.assertIn(self.change["path"], html)
        self.assertIn("x" * 120, html)
        self.assertEqual(html.count("remove target"), 1)
        self.assertIn('class="remove target"><i>81</i><i></i>', html)
        self.assertIn('class="add"><i></i><i>16</i>', html)
        self.assertIn("Wrap lines", html)

    def test_limited_evidence(self):
        """Partial history - Keep the uncertainty visible"""
        self.request.update(
            disclosure="redacted", provenance="reconstructed"
        )
        link = self.change["links"][0]
        link["relationship"] = "unknown"

        overview = render_report(self.report).split("<dialog")[0]
        labels = [
            "redacted",
            "reconstructed",
            "Unknown relationship",
            link["uncertainty"],
        ]
        for label in labels:
            self.assertIn(label, overview)
