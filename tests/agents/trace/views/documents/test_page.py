from base64 import b64encode
from hashlib import sha256
from unittest import TestCase

from tests.agents.trace.views.documents.page import (
    Page,
    load_report,
    view,
)
from tools.agents.trace.views.documents.page import render_report


class ReportTests(TestCase):
    def setUp(self):
        self.report = load_report()
        self.change = self.report["changes"][0]
        self.request = self.report["observations"][0]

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


class NavigationTests(TestCase):
    def setUp(self):
        self.report = load_report("activity.json")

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
