import os
import sys
import unittest
from contextlib import contextmanager
from shutil import get_terminal_size

from model.paths import REPORT, REPOSITORY, SELF_TESTS
from view.cli import print_empty_selection
from view.markdown_report import write_report
from view.progress import Progress
from presenter.python_results import PythonResults, describe_error
from presenter.python_results import safe_message
from model.result_tree import UNSUCCESSFUL, ResultItem, build_tree
from model.selection import Selection
from model.suites import load_suite
from view.terminal_tree import render_tree

# Purpose:
#   Run project suites independently and publish their results
#   before returning the combined exit status to the shell.


@contextmanager
def capture_errors(path, result):
    try:
        yield
    except unittest.SkipTest as reason:
        result.status = "SKIP"
        result.messages.append(safe_message(reason))
    except (Exception, SystemExit):
        # A broken suite must not prevent the next one running.
        result.status = "ERROR"
        error = describe_error(sys.exc_info(), source=path)
        result.messages.append(error)
    finally:
        os.chdir(REPOSITORY)


def run_project(selection: Selection, directories: list[str]) -> int:
    results = {}
    for path, message in selection.errors.items():
        results[path] = ResultItem(
            label=path.name + ("/" if path.is_dir() else ""),
            status="ERROR",
            messages=[message],
        )

    # Count before execution. Import each selected module only once.
    suites = {}
    total = 0
    for path in selection.files:
        result = ResultItem(label=path.name)
        results[path] = result
        with capture_errors(path, result):
            suite = load_suite(path)
            total += suite.countTestCases()
            suites[path] = suite

    progress = Progress("Infrastructure tests", total)
    for path, result in results.items():
        if result.status:
            message = "\n".join(result.messages)
            progress.issue(str(path), result.status, message)

    tests_started = 0
    unsuccessful = False
    for path, suite in suites.items():
        outcomes = PythonResults(progress)
        result = results[path]
        result.children = outcomes.items
        with capture_errors(path, result):
            suite.run(result=outcomes)
        if result.status:
            message = "\n".join(result.messages)
            progress.issue(str(path), result.status, message)
        tests_started += outcomes.testsRun
        if not outcomes.wasSuccessful():
            unsuccessful = True

    tree = build_tree(results)
    empty = not tests_started and tree.summary() == "NO TESTS"
    if not tests_started and tree.summary() not in UNSUCCESSFUL:
        tree.status = "NO TESTS"
        tree.messages.append("No project tests ran.")
        tree.messages.append(f"Use --self-test for {SELF_TESTS}/.")

    if empty:
        print_empty_selection(directories)
    elif not sys.stdout.isatty() or not tests_started:
        width = get_terminal_size().columns
        print(render_tree(tree, width=width))

    try:
        write_report(tree, destination=REPOSITORY / REPORT)
    except OSError as error:
        progress.issue(f"Cannot write {REPORT}", "ERROR", str(error))
        progress.finish()
        return 1

    if not empty:
        progress.finish(str(REPORT))

    status = tree.summary()
    if unsuccessful or status == "NO TESTS" or status in UNSUCCESSFUL:
        return 1
    return 0
