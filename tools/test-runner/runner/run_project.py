import os
import sys
import unittest
from shutil import get_terminal_size

from . import REPORT, REPOSITORY, SELF_TESTS
from .markdown_report import write_report
from .python_results import PythonResults, describe_error
from .python_results import safe_message
from .result_tree import UNSUCCESSFUL, ResultItem, build_tree
from .selection import Selection
from .suites import load_suite
from .terminal_tree import render_tree

# Purpose:
#   Run project suites independently and publish their results
#   before returning the combined exit status to the shell.


def run_project(selection: Selection) -> int:
    results = {}
    for path, message in selection.errors.items():
        results[path] = ResultItem(
            label=path.name + ("/" if path.is_dir() else ""),
            status="ERROR",
            messages=[message],
        )

    tests_started = 0
    for path in selection.files:
        outcomes = PythonResults()
        result = ResultItem(label=path.name, children=outcomes.items)
        try:
            suite = load_suite(path)
            suite.run(result=outcomes)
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

        tests_started += outcomes.testsRun
        results[path] = result

    tree = build_tree(results)
    if not tests_started and tree.summary() not in UNSUCCESSFUL:
        tree.status = "NO TESTS"
        tree.messages.append("No project tests found.")
        tree.messages.append(f"Use --self-test for {SELF_TESTS}/.")

    width = get_terminal_size().columns
    print(render_tree(tree, width=width))

    try:
        write_report(tree, destination=REPOSITORY / REPORT)
    except OSError as error:
        print(f"Cannot write {REPORT}: {error}", file=sys.stderr)
        return 1

    status = tree.summary()
    if status == "NO TESTS" or status in UNSUCCESSFUL:
        return 1
    return 0
