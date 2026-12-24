import os
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path

from discovery.manifests import plan
from discovery.paths import REPORT, REPOSITORY, SCENARIOS, SELF_TESTS
from discovery.selection import select_scenarios, select_tests
from discovery.suites import load_suite
from execution.progress import LiveResults, Progress
from reporting.live_display import LiveDisplay
from reporting.markdown_report import write_report
from reporting.terminal_tree import show_tree
from results.python_results import describe_error, safe_message
from results.result_tree import UNSUCCESSFUL, ResultItem, build_tree
from shell.cli import print_empty_selection, print_problem

# Purpose:
#   Run project suites independently and publish their results
#   before returning the combined exit status to the shell.


@contextmanager
def capture_errors(path, result, *, scenarios):
    try:
        yield
    except (Exception, SystemExit) as reason:
        if isinstance(reason, unittest.SkipTest) and not scenarios:
            result.status = "SKIP"
            result.messages.append(safe_message(reason))
            return

        # A broken suite must not prevent the next one running.
        result.status = "ERROR"
        error = describe_error(sys.exc_info(), source=path)
        result.messages.append(error)
    finally:
        os.chdir(REPOSITORY)


def run_project(directories: list[str], *, scenarios=False) -> int:
    try:
        if scenarios:
            selection = select_scenarios(directories)
            directories = directories or [str(SCENARIOS)]
        else:
            selection = select_tests(directories)
    except (OSError, ValueError) as error:
        print_problem(f"No tests ran.\n{error}")
        return 2

    planned = plan(selection, scenarios=scenarios)
    results, suites, total = load_project(
        selection, planned, scenarios=scenarios
    )
    heading = "Scenario tests" if scenarios else "Component tests"
    progress = Progress(total, LiveDisplay(heading))
    for path, result in results.items():
        report_issue(progress, path, result)

    successful = execute(
        suites, results, progress, scenarios=scenarios
    )
    tree = build_tree(results)
    status = tree.summary()
    empty = not progress.summary.total and status == "NO TESTS"
    if not progress.summary.total and status not in UNSUCCESSFUL:
        tree.status = "NO TESTS"
        if scenarios:
            for directory in directories:
                message = f"No tests ran in {Path(directory)}/."
                tree.messages.append(message)
        else:
            tree.messages.append("No component tests ran.")
            advice = f"Use --self-test for {SELF_TESTS}/."
            tree.messages.append(advice)

    if empty:
        print_empty_selection(directories)
    else:
        show_tree(tree, force=not progress.summary.total)

    try:
        write_report(tree, destination=REPOSITORY / REPORT)
    except OSError as error:
        progress.issue(f"Cannot write {REPORT}", "ERROR", str(error))
        progress.finish()
        return 1

    if not empty:
        progress.finish(str(REPORT))

    if not successful or not progress.summary.total:
        return 1
    return 1 if status in UNSUCCESSFUL else 0


def load_project(selection, planned, *, scenarios):
    results = {}
    errors = selection.errors | planned.errors
    for path, message in errors.items():
        results[path] = ResultItem(
            label=path.name + ("/" if path.is_dir() else ""),
            status="ERROR",
            messages=[message],
        )

    # Count before execution. Import each selected module only once.
    suites = {}
    total = 0
    scenario_targets = planned.targets if scenarios else None
    paths = dict.fromkeys(target.path for target in planned.targets)
    for path in paths:
        result = ResultItem(label=path.name)
        results[path] = result
        with capture_errors(path, result, scenarios=scenarios):
            suite = load_suite(
                path, scenario_targets=scenario_targets
            )
            total += suite.countTestCases()
            suites[path] = suite

    return results, suites, total


def report_issue(progress, path, result):
    if result.status:
        message = "\n".join(result.messages)
        progress.issue(str(path), result.status, message)


def execute(suites, results, progress, *, scenarios):
    successful = True
    for path, suite in suites.items():
        outcomes = LiveResults(progress, scenarios=scenarios)
        result = results[path]
        result.children = outcomes.items
        with capture_errors(path, result, scenarios=scenarios):
            suite.run(result=outcomes)
        report_issue(progress, path, result)
        if not outcomes.wasSuccessful():
            successful = False
    return successful
