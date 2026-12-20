import unittest
from unittest.mock import Mock

from execution.progress import LiveResults
from execution.steps import Scenario


class StepProgressTests(unittest.TestCase):
    def run_case(self, case):
        progress = Mock()
        result = LiveResults(progress)
        case("test_report").run(result)
        return result, progress

    def test_setup_error_reports_one_issue_without_a_test(self):
        """Setup failure - Reports the error before the first case"""
        class Report(Scenario):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError("Missing report")

            def test_report(self):
                self.fail("Setup failed")

        suite = unittest.TestSuite([Report("test_report")])
        progress = Mock()
        result = LiveResults(progress)
        suite.run(result)

        issue, = result.items
        self.assertEqual("ERROR", issue.status)
        self.assertIn("Missing report", issue.messages[0])
        progress.issue.assert_called_once_with(
            issue.label, issue.status, issue.messages[0]
        )
        progress.start_test.assert_not_called()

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

    def test_skipped_cleanup_preserves_a_failed_test(self):
        """Skipped cleanup - Keeps the original failure"""
        class Report(Scenario):
            def test_report(self):
                self.fail("Invalid gateway")

            def tearDown(self):
                with self.step("Cleanup"):
                    self.skipTest("No cleanup required")

        result, progress = self.run_case(Report)

        self.assertEqual("FAIL", result.items[0].summary())
        self.assertFalse(result.wasSuccessful())
        status, message = progress.finish_test.call_args.args
        self.assertEqual("FAIL", status)
        self.assertIn("Invalid gateway", message)

    def test_blocked_verification_cannot_pass_a_skipped_subtest(self):
        """Skipped subtest - Keeps the verification blocked"""
        class Report(Scenario):
            def test_report(self):
                read = self.step("Read")
                check = self.step("Check")
                with self.subTest(site="home"):
                    with read:
                        self.skipTest("Offline")
                    with check:
                        self.fail("Unreachable")

        result, progress = self.run_case(Report)

        self.assertEqual("SKIP", result.items[0].summary())
        progress.finish_test.assert_called_once_with("SKIP", "")
        progress.finish_step.assert_called_with("Check", "BLOCKED")

    def test_expected_error_may_be_caught_around_the_step(self):
        """Expected error - Closes only the current step"""
        class Report(Scenario):
            def test_report(self):
                with self.assertRaises(ValueError):
                    with self.step("Reject invalid VLAN"):
                        raise ValueError("Invalid VLAN")
                self.fail("Unrelated failure")

        result, progress = self.run_case(Report)

        test, = result.items
        self.assertEqual("FAIL", test.summary())
        self.assertEqual("PASS", test.children[0].status)
        self.assertIn("Unrelated failure", test.messages[0])

    def test_pending_exception_clears_on_success(self):
        """Caught error - Completes the enclosing test"""
        class Report(Scenario):
            def test_report(self):
                with self.assertRaises(ValueError):
                    with self.step("Read"):
                        raise ValueError("Missing")

        result, progress = self.run_case(Report)

        self.assertTrue(result.wasSuccessful())
        self.assertEqual("PASS", result.items[0].summary())
        progress.finish_test.assert_called_once_with("PASS", "")

    def test_identical_step_names_keep_subtest_values(self):
        """Repeated step - Names each failing VLAN"""
        class Report(Scenario):
            def test_report(self):
                for vlan in (22, 23):
                    with self.subTest(vlan=vlan):
                        with self.step("Verify"):
                            self.fail("Not configured")

        result, progress = self.run_case(Report)

        self.assertEqual(2, len(result.failures))
        for index, value in enumerate(("vlan=22", "vlan=23")):
            item = result.items[0].children[index]
            self.assertIn(value, "\n".join(item.messages))
            event = progress.finish_step.call_args_list[index]
            self.assertIn(value, event.args[2])

    def test_step_keeps_error_from_earlier_subtest(self):
        """Later skip - Keeps the failed subtest visible"""
        class Report(Scenario):
            def test_report(self):
                with self.step("Check"):
                    with self.subTest(vlan=22):
                        self.fail("Bad VLAN")
                    self.skipTest("Last check unavailable")

        result, progress = self.run_case(Report)

        self.assertEqual("FAIL", result.items[0].summary())
        label, status, message = progress.finish_step.call_args.args
        self.assertEqual("FAIL", status)
        self.assertIn("Bad VLAN", message)
        self.assertIn("Last check unavailable", message)
