import json
from unittest import TestCase

from tests.agents.trace.fixtures.trial import Trial
from tools.agents.trace.models.diffs import selected_hunk


class SelectedHunkTests(TestCase):
    def test_excludes_following_hunk(self):
        """Selection - Stop at the next hunk header"""
        first = "@@ -1 +1 @@\n-old\n+new\n"
        following = "@@ -9 +9 @@\n-other\n+unrelated\n"
        patch = (first + following).encode()

        result = selected_hunk(patch, side="new", line=1)
        self.assertEqual(result, first)


class DiffTests(Trial):
    def test_wrong_diff(self):
        """Regeneration - Verify the hunk and the selected line"""
        for field, value in [
            ("diff", self.change["diff"].replace("len", "sum")),
            ("parent", "4" * 40),
            ("revision", "5" * 40),
            ("path", "other.py"),
            ("side", "old"),
            ("line", 1234),
            ("line", 1),
        ]:
            with self.subTest(field=field, value=value):
                change = {**self.change, field: value}
                report = dict(self.report, changes=[change])
                self.output.write_text(json.dumps(report))
                target = self.directory / f"{field}-{value == 1}.html"

                result = self.run_trace("render", self.output, target)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())

    def test_move_within_hunk(self):
        """Regeneration - A second addition is a different target"""
        code = (
            b"def count(order):\n"
            b"    parcels = order.parcels\n"
            b"    return len(parcels)\n"
        )
        self.data["head"] = self.snapshot(code, self.base)
        self.selected["revision"] = self.data["head"]
        report = self.accepted()
        change = report["changes"][0]
        self.assertIn("+    return len(parcels)", change["diff"])

        change["line"] = 3
        self.output.write_text(json.dumps(report))
        target = self.directory / "moved.html"
        result = self.run_trace("render", self.output, target)
        self.assertIn("diff fingerprint mismatch", result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())
