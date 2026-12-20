import unittest
from pathlib import Path

from execution.steps import Scenario


class StepTests(unittest.TestCase):
    def test_steps_also_work_in_plain_unittest(self):
        """Standard unittest - Runs assertions without a display"""
        class Report(Scenario):
            def test_report(self):
                with self.step("Check status"):
                    self.fail("Status missing")

        result = Report("test_report").run()
        failure, = result.failures
        self.assertIn("Status missing", failure[1])

    def test_labels_must_be_readable_strings(self):
        """Invalid step name - Rejects the step before recording"""
        class Report(Scenario):
            def test_report(self):
                for label in (Path("file.txt"), "   "):
                    with self.assertRaisesRegex(ValueError, "label"):
                        self.step(label)

        result = Report("test_report").run()
        self.assertTrue(result.wasSuccessful(), result.failures)
