import unittest

from results.result_tree import ResultItem
from reporting.terminal_tree import render_tree


class TerminalTreeTests(unittest.TestCase):
    def test_failure_stays_with_its_test_before_passing_sibling(self):
        """Failed check - Keeps the reason with its test"""
        checks = [
            ResultItem("user-data", "FAIL", ["Missing version"]),
            ResultItem("meta-data", "PASS"),
        ]
        test = ResultItem("Seed files", children=checks)
        root = ResultItem("test_seed.py", children=[test])

        terminal = render_tree(root, width=70)

        self.assertEqual(
            "test_seed.py  FAIL\n"
            "└── Seed files  FAIL\n"
            "    ├── user-data  FAIL\n"
            "    │     Missing version\n"
            "    └── meta-data  PASS",
            terminal,
        )

    def test_wrapped_title_keeps_status_on_first_line(self):
        """Wrapped test name - Shows status on the first line"""
        title = "Bad checksum preserves previous ISO"
        checks = [
            ResultItem(title, "PASS"),
            ResultItem("Reuse", "PASS"),
        ]
        root = ResultItem("tests/", children=checks)

        terminal = render_tree(root, width=32)

        self.assertEqual(
            "tests/  PASS\n"
            "├── Bad checksum preserves  PASS\n"
            "│   previous ISO\n"
            "└── Reuse  PASS",
            terminal,
        )

    def test_narrow_output_wraps_prose_and_preserves_spacing(self):
        """Narrow output - Preserves meaningful spacing"""
        messages = [
            "No matching file was found",
            "  version:  1\nActual:   'a  b'",
        ]
        root = ResultItem("Seed", "FAIL", messages)

        terminal = render_tree(root, width=14)

        self.assertEqual(
            "Seed  FAIL\n"
            "  No matching\n"
            "  file was\n"
            "  found\n"
            "    version:  1\n"
            "  Actual:   'a  b'",
            terminal,
        )

    def test_branch_and_status_can_exceed_terminal_width(self):
        """Tiny terminal - Preserves branches and results"""
        check = ResultItem("Read file", "ERROR", ["No file"])
        root = ResultItem("tests/", children=[check])

        terminal = render_tree(root, width=1)

        self.assertEqual(
            "tests/  ERROR\n"
            "└── Read  ERROR\n"
            "    file\n"
            "      No\n"
            "      file",
            terminal,
        )
