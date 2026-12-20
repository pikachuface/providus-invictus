import unittest
from unittest.mock import Mock

from presenter.python_results import PythonResults
from model.steps import Scenario


class StepTests(unittest.TestCase):
    def run_case(self, case):
        progress = Mock()
        result = PythonResults(progress)
        case("test_report").run(result)
        return result, progress

    def test_assertion_failure_identifies_the_step(self):
        """Failed check - Names the step and keeps the reason"""
        class Report(Scenario):
            def test_report(self):
                with self.step("Load report"):
                    self.assertTrue(True)

                with self.step("Check status"):
                    self.assertEqual("ERROR", "PASS")

        result, progress = self.run_case(Report)

        self.assertFalse(result.wasSuccessful())
        self.assertEqual(1, result.testsRun)
        test, = result.items
        self.assertEqual("FAIL", test.summary())
        load, check = test.children
        self.assertEqual("PASS", load.status)
        self.assertEqual("FAIL", check.status)
        self.assertIn("AssertionError", check.messages[0])
        progress.start_step.assert_called_with("Check status")
        self.assertEqual(2, progress.finish_step.call_count)
        progress.finish_test.assert_called_once_with("FAIL", "")

    def test_unreached_steps_stay_blocked(self):
        """Skipped prerequisite - Leaves the next step blocked"""
        class Report(Scenario):
            def test_report(self):
                read = self.step("Read")
                check = self.step("Check")
                with read:
                    self.skipTest("Unavailable")
                with check:
                    self.fail("Unreachable")

        result, progress = self.run_case(Report)

        self.assertEqual("SKIP", result.items[0].summary())
        self.assertEqual(1, len(result.skipped))
        progress.finish_step.assert_called_with("Check", "BLOCKED")
        progress.start_step.assert_called_once_with("Read")

    def test_subtests_can_report_independent_failures(self):
        """Independent checks - Reports both failures"""
        class Report(Scenario):
            def test_report(self):
                for name in ("Site", "Gateway"):
                    with self.subTest(field=name):
                        with self.step(name):
                            self.fail(name)

        result, progress = self.run_case(Report)

        self.assertEqual(2, len(result.failures))
        self.assertEqual(2, progress.finish_step.call_count)
        self.assertEqual("FAIL", result.items[0].summary())

    def test_steps_also_work_in_plain_unittest(self):
        """Standard unittest - Runs assertions without a display"""
        class Report(Scenario):
            def test_report(self):
                with self.step("Check status"):
                    self.fail("Status missing")

        result = Report("test_report").run()
        failure, = result.failures
        self.assertIn("Status missing", failure[1])
