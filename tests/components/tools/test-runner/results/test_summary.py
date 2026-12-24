import unittest

from results.summary import RunSummary


class SummaryTests(unittest.TestCase):
    def test_setup_errors_do_not_count_as_completed_tests(self):
        """Setup error - Counts only tests that actually ran"""
        summary = RunSummary()
        summary.issue("ERROR")
        summary.complete("PASS")

        self.assertEqual(1, summary.total)
        self.assertEqual(1, summary.passed)
        self.assertEqual(0, summary.errors)
        self.assertEqual(1, summary.outside_errors)

    def test_unexpected_success_counts_as_failure(self):
        """Unexpected success - Counts as a failed test"""
        summary = RunSummary()
        summary.complete("UNEXPECTED SUCCESS")
        summary.complete("FAIL")
        summary.complete("EXPECTED FAILURE")

        self.assertEqual(3, summary.total)
        self.assertEqual(2, summary.failed)
        self.assertEqual(1, summary.expected_failures)
