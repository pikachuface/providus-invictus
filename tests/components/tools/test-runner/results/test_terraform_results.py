import json
from pathlib import Path

from results.result_tree import build_tree
from execution.steps import Scenario
from results.terraform_results import read_report

# Purpose:
#   Simulate OpenTofu results without starting a provider or
#   connecting to a router.

PORTS = Path("tests/components/home/ports.tofutest.hcl")


class OpenTofuResultTests(Scenario):
    def test_diagnostic_stays_with_failed_run(self):
        """Failed run - Keeps the error with the affected check"""
        events = [
            {
                "type": "test_file",
                "test_file": {"path": str(PORTS), "status": "fail"},
            },
            {
                "type": "test_run",
                "test_run": {
                    "path": str(PORTS),
                    "run": "access_point",
                    "status": "fail",
                },
            },
            {
                "type": "diagnostic",
                "@testfile": str(PORTS),
                "@testrun": "access_point",
                "diagnostic": {
                    "severity": "error",
                    "summary": "Test assertion failed",
                    "detail": "Simulated port mismatch",
                },
            },
            {
                "type": "test_run",
                "test_run": {
                    "path": str(PORTS),
                    "run": "workstation",
                    "status": "skip",
                },
            },
        ]
        output = "\n".join(json.dumps(event) for event in events)

        with self.step("Read the simulated test results"):
            results = read_report(output, [PORTS])

        with self.step("Check the failed access point test"):
            self.assertEqual("FAIL", build_tree(results).summary())
            failed, skipped = results[PORTS].children
            self.assertEqual("access_point", failed.label)
            self.assertEqual("FAIL", failed.summary())
            self.assertIn("Simulated port mismatch", failed.messages)

        with self.step("Check the skipped workstation test"):
            self.assertEqual("SKIP", skipped.summary())
            self.assertEqual([], skipped.messages)

    def test_missing_file_result_reports_error(self):
        """Missing file result - Reports an error"""
        read = self.step("Read incomplete test results")
        verify_status = self.step("Check the file status")
        verify_reason = self.step("Check the diagnostic")

        with read:
            results = read_report("", [PORTS])

        with verify_status:
            self.assertEqual("ERROR", results[PORTS].summary())

        with verify_reason:
            message = results[PORTS].messages[0]
            self.assertIn("Missing OpenTofu", message)

    def test_unknown_status_cannot_pass(self):
        """Unknown status - Rejects the result"""
        event = {
            "type": "test_file",
            "test_file": {"path": str(PORTS), "status": "unknown"},
        }

        with self.step("Verify the error names the invalid status"):
            with self.assertRaisesRegex(ValueError, "unknown"):
                read_report(json.dumps(event), [PORTS])
