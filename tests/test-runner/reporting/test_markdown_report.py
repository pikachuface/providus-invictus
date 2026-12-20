import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from reporting.markdown_report import render_markdown, write_report
from results.result_tree import ResultItem


class MarkdownReportTests(unittest.TestCase):
    def test_escaped_text_keeps_branches_and_failure_emphasis(self):
        """Markup in errors - Keeps the report readable"""
        checks = [
            ResultItem("<a&b>", "FAIL", ["Got </pre> & <b>"]),
            ResultItem("Next", "PASS"),
        ]
        root = ResultItem("tests/", children=checks)

        report = render_markdown(root)

        self.assertEqual(
            "# Test results\n\n"
            "<pre>\n"
            "tests/     <strong>FAIL</strong>\n"
            "├── &lt;a&amp;b&gt;  <strong>FAIL</strong>\n"
            "│     Got &lt;/pre&gt; &amp; &lt;b&gt;\n"
            "└── Next   PASS\n"
            "</pre>\n",
            report,
        )

    def test_wrapped_title_aligns_with_long_status(self):
        """Wrapped titles - Keep status columns aligned"""
        title = (
            "Check the contents of the generated configuration file"
        )
        checks = [
            ResultItem("Check", "UNEXPECTED SUCCESS"),
            ResultItem(title, "PASS"),
        ]
        root = ResultItem("tests/", children=checks)

        report = render_markdown(root)

        self.assertIn("<strong>UNEXPECTED SUCCESS</strong>", report)
        plain = report.replace("<strong>", "")
        rows = plain.replace("</strong>", "").splitlines()
        failed = next(row for row in rows if "├── Check" in row)
        passed = next(row for row in rows if "└── Check" in row)
        status_column = failed.index("UNEXPECTED SUCCESS")
        self.assertEqual(status_column, passed.index("PASS"))
        self.assertIn("    configuration file", rows)
        self.assertLessEqual(max(map(len, rows)), 70)

    def test_writes_complete_utf8_report_in_new_directory(self):
        """First report - Creates a complete UTF-8 file"""
        check = ResultItem("Read café", "ERROR", ["Invalid £ value"])
        root = ResultItem("tests/", children=[check])
        expected = render_markdown(root).encode("utf-8")

        with TemporaryDirectory() as directory:
            path = Path(directory) / "results" / "overview.md"

            write_report(root, path)

            self.assertEqual(expected, path.read_bytes())
            self.assertEqual([path], list(path.parent.iterdir()))

    def test_failed_replacement_preserves_previous_report(self):
        """Failed replacement - Preserves the last report"""
        root = ResultItem("Read café", "PASS")
        expected = render_markdown(root).encode("utf-8")
        previous = b"Previous report\n"

        def refuse_replacement(source, destination):
            self.assertEqual(expected, Path(source).read_bytes())
            self.assertEqual(previous, Path(destination).read_bytes())
            raise PermissionError

        with TemporaryDirectory() as directory:
            path = Path(directory) / "overview.md"
            path.write_bytes(previous)

            with patch.object(
                Path,
                "replace",
                autospec=True,
                side_effect=refuse_replacement,
            ):
                with self.assertRaises(PermissionError):
                    write_report(root, path)

            self.assertEqual(previous, path.read_bytes())
            self.assertEqual([path], list(path.parent.iterdir()))
