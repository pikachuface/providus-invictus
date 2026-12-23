import json
import shutil
import subprocess
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase

from tools.agents.trace.renderer import render_report


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.ids = []
        self.links = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))
        for name, value in attrs:
            if name == "id":
                self.ids.append(value)
            if name == "href":
                self.links.append(value)


class ReportTests(TestCase):
    def setUp(self):
        fixture = Path(__file__).parent / "fixtures" / "report.json"
        self.report = json.loads(fixture.read_text("utf-8"))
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

    def test_markup(self):
        """Hostile fields - Cannot add tags or change attributes"""
        hunk = "@@ -1,0 +2 @@\n+"
        self.change["diff"] = hunk + "safe\n"
        clean = Page(render_report(self.report))
        self.assertTrue(clean.links)
        payload = (
            '"></style></script><img src="https://invalid.test">'
            "<script>alert(1)</script>&"
        )
        self.report.update(title=payload, repository=payload)
        self.change.update(
            id=payload, path=payload, diff=hunk + payload + "\n"
        )
        self.request.update(
            id=payload, text=payload, focus=payload, kind=payload
        )
        self.change["links"][0].update(
            observation=payload, label=payload, reviewer=payload
        )

        html = render_report(self.report)
        self.assertIn("&lt;script&gt;alert(1)", html)
        self.assertEqual(clean.tags, Page(html).tags)

    def test_navigation(self):
        """Repeated source - Stable local links and unique IDs"""
        second = dict(self.change, id="other", title="Other change")
        self.report["changes"].append(second)

        html = render_report(self.report)
        self.assertEqual(html, render_report(self.report))

        page = Page(html)
        self.assertEqual(len(set(page.ids)), len(page.ids))
        self.assertGreaterEqual(len(set(page.links)), 5)
        for link in page.links:
            self.assertTrue(link.startswith("#"))
            self.assertIn(link[1:], page.ids)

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

    def test_content_policy(self):
        """Offline assets - Only allow the shipped style and script"""
        html = render_report(self.report)
        policy = next(
            dict(attributes)["content"]
            for tag, attributes in Page(html).tags
            if tag == "meta" and "http-equiv" in dict(attributes)
        )
        self.assertIn("default-src 'none'", policy)
        self.assertIn("base-uri 'none'", policy)
        self.assertIn("form-action 'none'", policy)
        for tag in ("script", "style"):
            self.assertEqual(html.count(f"<{tag}>"), 1)
            body = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            digest = sha256(body.encode()).digest()
            encoded = b64encode(digest).decode()
            self.assertIn(f"{tag}-src 'sha256-{encoded}'", policy)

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

    def test_filter(self):
        """Filter simulation - Hide and restore the selected diff"""
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is needed for the DOM simulation.")
        simulation = Path(__file__).with_name("filter.js")
        html = render_report(self.report)
        script = html.split("<script>")[1].split("</script>")[0]

        result = subprocess.run(
            [node, simulation], input=script, text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
