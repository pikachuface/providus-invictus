import json
import unittest
from pathlib import Path

from runner.result_tree import build_tree
from runner.terraform_results import read_report

# Purpose:
#   Simulate OpenTofu results without starting a provider or
#   connecting to a router.

PORTS = Path("tests/home/ports.tofutest.hcl")


class OpenTofuResultTests(unittest.TestCase):
    def test_diagnostic_stays_with_failed_run(self):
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

        results = read_report(output, [PORTS])

        self.assertEqual("FAIL", build_tree(results).summary())
        failed, skipped = results[PORTS].children
        self.assertEqual("access_point", failed.label)
        self.assertEqual("FAIL", failed.summary())
        self.assertIn("Simulated port mismatch", failed.messages)
        self.assertEqual("SKIP", skipped.summary())
        self.assertEqual([], skipped.messages)

    def test_missing_file_result_cannot_pass(self):
        results = read_report("", [PORTS])

        self.assertEqual("ERROR", results[PORTS].summary())
        self.assertIn("Missing OpenTofu", results[PORTS].messages[0])

    def test_unknown_status_cannot_pass(self):
        event = {
            "type": "test_file",
            "test_file": {"path": str(PORTS), "status": "unknown"},
        }

        with self.assertRaisesRegex(ValueError, "unknown"):
            read_report(json.dumps(event), [PORTS])
