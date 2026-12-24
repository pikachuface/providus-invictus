import unittest
from pathlib import Path

from results.result_tree import ResultItem, build_tree


class ResultTreeTests(unittest.TestCase):
    def test_same_file_name_in_different_suites(self):
        """Matching filenames - Keep separate suite results"""
        network = Path("tests/components/infrastructure/network")
        passing = ResultItem(label="test_ports.py", status="PASS")
        failing = ResultItem(label="test_ports.py", status="FAIL")
        files = {
            network / "home/test_ports.py": passing,
            network / "lab/test_ports.py": failing,
        }

        tree = build_tree(files)

        self.assertEqual("FAIL", tree.summary())
        components, = tree.children
        self.assertEqual("components/", components.label)
        infrastructure, = components.children
        self.assertEqual("infrastructure/", infrastructure.label)
        network_group, = infrastructure.children
        self.assertEqual("network/", network_group.label)

        home, lab = network_group.children
        self.assertEqual("home/", home.label)
        self.assertEqual([passing], home.children)
        self.assertEqual("lab/", lab.label)
        self.assertEqual([failing], lab.children)

    def test_empty_selection_never_reports_a_pass(self):
        """Empty selection - Reports no tests"""
        tree = build_tree({})

        self.assertEqual("NO TESTS", tree.summary())

    def test_passing_parent_cannot_hide_a_failed_subtest(self):
        """Failed subtest - Overrides a passing parent"""
        failure = ResultItem(label="Gateway", status="FAIL")
        test = ResultItem(
            label="Management",
            status="PASS",
            children=[failure],
        )

        self.assertEqual("FAIL", test.summary())

    def test_passing_subtest_cannot_hide_the_parent_outcome(self):
        """Passing subtest - Preserves the parent outcome"""
        passing = ResultItem(label="Gateway", status="PASS")
        for outcome in ("SKIP", "EXPECTED FAILURE"):
            with self.subTest(outcome=outcome):
                test = ResultItem(
                    label="Settings",
                    status=outcome,
                    children=[passing],
                )

                self.assertEqual(outcome, test.summary())

    def test_invalid_outcome_cannot_turn_into_success(self):
        """Unknown outcome - Rejects the result"""
        unknown = ResultItem(label="Ports", status="FAILED")
        passing = ResultItem(label="VLANs", status="PASS")
        suite = ResultItem(label="Site", children=[unknown, passing])

        with self.assertRaisesRegex(ValueError, "FAILED"):
            suite.summary()
