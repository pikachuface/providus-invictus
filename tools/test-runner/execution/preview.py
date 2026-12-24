import sys
from time import sleep

from results.result_tree import ResultItem
from execution.progress import Progress
from shell.cli import print_preview_footer, print_preview_header
from reporting.live_display import LiveDisplay

# Purpose:
#   Exercise the real display without loading a test or publishing
#   simulated failures as the latest project results.

STEP_SECONDS = 0.18
SLOW_STEP_SECONDS = 1.5


def examples():
    yield ResultItem(
        "tools/test-runner - Valid report - Loads both suites",
        children=[ResultItem("Check both suite names", "PASS")],
    )
    yield ResultItem(
        "tools/test-runner - Missing file result - Reports an error",
        children=[
            ResultItem("Load simulated test data", "PASS"),
            ResultItem("Read incomplete test results", "PASS"),
            ResultItem("Verify the missing file is named", "PASS"),
        ],
    )
    yield ResultItem(
        "tools/test-runner - Unexpected success - Fails the run",
        children=[
            ResultItem("Read the test report", "PASS"),
            ResultItem(
                "Check the exit status",
                "FAIL",
                ["Expected    1\nReceived    0\n"
                 "tests/components/example/test_status.py:18"],
            ),
        ],
    )
    yield ResultItem(
        "tools/test-runner - Saved report - Restores test results",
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
        "network - Reserved addresses - Match both devices",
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
        "network - Remote site - Responds to a status check",
        children=[
            ResultItem("Check connection", "SKIP", ["Offline mode"]),
        ],
    )


def show_preview() -> None:
    print_preview_header()
    cases = list(examples())
    display = LiveDisplay("Mock tests", stream=sys.stdout)
    progress = Progress(len(cases), display)
    for case in cases:
        progress.start_test(case.label)
        for step in case.children:
            status = step.summary()
            if status != "BLOCKED":
                progress.start_step(step.label)
                if display.interactive:
                    slow = status == "ERROR"
                    sleep(SLOW_STEP_SECONDS if slow else STEP_SECONDS)
            message = "\n".join(step.messages)
            progress.finish_step(step.label, status, message)
        progress.finish_test(case.summary())

    progress.finish()
    print_preview_footer()
