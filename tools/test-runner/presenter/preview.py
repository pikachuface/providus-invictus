import sys
from time import sleep

from view.cli import print_empty_selection
from view.progress import Progress
from model.result_tree import ResultItem

# Purpose:
#   Exercise the real display without loading a test or publishing
#   simulated failures as the latest project results.

STEP_SECONDS = 0.18
SLOW_STEP_SECONDS = 1.5


def examples():
    yield ResultItem(
        "Test Runner - Valid report - Loads both suites",
        children=[ResultItem("Check both suite names", "PASS")],
    )
    yield ResultItem(
        "Test Runner - Missing file result - Reports an error",
        children=[
            ResultItem("Load simulated test data", "PASS"),
            ResultItem("Read incomplete test results", "PASS"),
            ResultItem("Verify the missing file is named", "PASS"),
        ],
    )
    yield ResultItem(
        "Test Runner - Unexpected success - Fails the run",
        children=[
            ResultItem("Read the test report", "PASS"),
            ResultItem(
                "Check the exit status",
                "FAIL",
                ["Expected    1\nReceived    0\n"
                 "tests/example/test_status.py:18"],
            ),
        ],
    )
    yield ResultItem(
        "Test Runner - Saved report - Restores test results",
        children=[
            ResultItem("Locate the previous report", "PASS"),
            ResultItem(
                "Open the saved report",
                "ERROR",
                ["PermissionError: Cannot open simulated report."],
            ),
            ResultItem("Check the restored results", "BLOCKED"),
        ],
    )
    yield ResultItem(
        "Network - Reserved addresses - Match both devices",
        children=[
            ResultItem(
                "Check gateway", "FAIL", ["Expected .1, got .2"]
            ),
            ResultItem(
                "Check access point", "FAIL", ["Expected .2, got .1"]
            ),
        ],
    )
    yield ResultItem(
        "Network - Remote site - Responds to a status check",
        children=[
            ResultItem("Check connection", "SKIP", ["Offline mode"]),
        ],
    )


def show_preview() -> None:
    print("MOCK PREVIEW   All results are simulated.\n")
    print_empty_selection([])
    print()
    cases = list(examples())
    progress = Progress("Mock tests", len(cases), stream=sys.stdout)
    for case in cases:
        progress.start_test(case.label)
        for step in case.children:
            status = step.summary()
            if status != "BLOCKED":
                progress.start_step(step.label)
                if progress.interactive:
                    slow = status == "ERROR"
                    sleep(SLOW_STEP_SECONDS if slow else STEP_SECONDS)
            if status == "PASS":
                status = "OK"
            message = "\n".join(step.messages)
            progress.finish_step(step.label, status, message)
        progress.finish_test(case.summary())

    progress.finish()
    print("Preview complete. No tests ran or reports changed.")
