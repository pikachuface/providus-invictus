import importlib.util
import sys
import unittest
from pathlib import Path
from shutil import get_terminal_size

from . import SELF_TESTS, TESTS
from .markdown_report import write_report
from .python_results import PythonResults, describe_error
from .result_tree import UNSUCCESSFUL, ResultItem, build_tree
from .terminal_tree import render_tree

# Purpose:
#   Run project suites independently and publish their results
#   before returning the combined exit status to the shell.

REPORT = TESTS / "results/overview.md"


def run_file(path: Path) -> ResultItem:
    # Separate modules can share a filename across sites.
    name = ".".join(path.with_suffix("").parts)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)

    suite = unittest.TestLoader().loadTestsFromModule(module)
    results = PythonResults()
    suite.run(result=results)
    return ResultItem(label=path.name, children=results.items)


def run_project(files: list[Path]) -> int:
    results = {}
    for path in files:
        try:
            result = run_file(path)
        except unittest.SkipTest as reason:
            result = ResultItem(label=path.name, status="SKIP")
            result.messages.append(str(reason))
        except (Exception, SystemExit):
            # A broken suite must not prevent the next one running.
            result = ResultItem(label=path.name, status="ERROR")
            result.messages.append(describe_error(sys.exc_info()))
        results[path] = result

    tree = build_tree(results)
    status = tree.summary()
    if status == "NO TESTS":
        tree.messages.append("No project tests found.")
        tree.messages.append(f"Use --self-test for {SELF_TESTS}/.")

    width = get_terminal_size().columns
    print(render_tree(tree, width=width))

    try:
        write_report(tree, destination=REPORT)
    except OSError as error:
        print(f"Cannot write {REPORT}: {error}", file=sys.stderr)
        return 1

    if status == "NO TESTS" or status in UNSUCCESSFUL:
        return 1
    return 0
