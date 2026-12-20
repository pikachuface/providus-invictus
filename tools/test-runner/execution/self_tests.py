import os
import unittest

from discovery.paths import REPOSITORY, SELF_TESTS, self_test_files
from discovery.suites import load_suite
from execution.progress import Progress
from results.python_results import PythonResults
from shell.cli import print_problem
from reporting.live_display import LiveDisplay


def failed_import(path, error):
    def test_import():
        raise error

    return unittest.FunctionTestCase(
        test_import, description=str(path)
    )


def run_self_tests() -> int:
    if not SELF_TESTS.is_dir():
        print_problem(f"Restore the missing {SELF_TESTS}/")
        return 1

    try:
        paths = list(self_test_files())
    except OSError as error:
        print_problem(f"Cannot read {SELF_TESTS}/: {error}")
        return 1

    suite = unittest.TestSuite()
    for path in paths:
        try:
            suite.addTest(load_suite(path))
        except (Exception, SystemExit) as error:
            suite.addTest(failed_import(path, error))
        finally:
            os.chdir(REPOSITORY)

    total = suite.countTestCases()
    if not total:
        print_problem(f"No tests found in {SELF_TESTS}/")
        return 1

    progress = Progress(total, LiveDisplay("Runner self-tests"))
    result = PythonResults(progress)
    suite.run(result)
    progress.finish()
    return 0 if result.wasSuccessful() else 1
