import os
import unittest

from discovery.manifests import plan
from discovery.paths import REPOSITORY, SELF_TESTS
from discovery.selection import select_root
from discovery.suites import load_suite
from execution.progress import LiveResults, Progress
from reporting.live_display import LiveDisplay
from shell.cli import print_problem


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
        selection = select_root(SELF_TESTS)
    except (OSError, RuntimeError) as error:
        print_problem(f"Cannot read {SELF_TESTS}/: {error}")
        return 1

    planned = plan(selection, scenarios=False)
    if planned.errors:
        print_problem("Invalid runner manifests. No tests ran.")
        for message in (selection.errors | planned.errors).values():
            print_problem(message)
        return 1

    suite = unittest.TestSuite()
    for path, message in selection.errors.items():
        suite.addTest(failed_import(path, OSError(message)))
    for target in planned.targets:
        path = target.path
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
    result = LiveResults(progress)
    suite.run(result)
    progress.finish()
    return 0 if result.wasSuccessful() else 1
