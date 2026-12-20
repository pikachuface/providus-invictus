import os
import sys
import unittest
from tempfile import TemporaryDirectory

from model.paths import REPOSITORY, SELF_TESTS, self_test_files
from view.cli import parse_arguments
from model.suites import load_suite

# Purpose:
#   Give both launchers the same arguments and exit status.


def failed_import(path, error):
    def test_import():
        raise error

    return unittest.FunctionTestCase(
        test_import, description=str(path)
    )


def run_self_tests() -> int:
    from view.progress import Progress
    from presenter.python_results import PythonResults

    if not SELF_TESTS.is_dir():
        print(f"Restore the missing {SELF_TESTS}/", file=sys.stderr)
        return 1

    try:
        paths = list(self_test_files())
    except OSError as error:
        print(f"Cannot read {SELF_TESTS}/: {error}", file=sys.stderr)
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
        print(f"No tests found in {SELF_TESTS}/", file=sys.stderr)
        return 1

    progress = Progress("Runner self-tests", total)
    result = PythonResults(progress)
    suite.run(result)
    progress.finish()
    return 0 if result.wasSuccessful() else 1


def main() -> int:
    args = parse_arguments()

    os.chdir(REPOSITORY)
    sys.path.insert(1, str(REPOSITORY))

    if args.mock_test:
        from presenter.preview import show_preview

        show_preview()
        return 0
    if args.self_test:
        return run_self_tests()

    # Keep self-tests available if the project runner cannot import.
    from presenter.project import run_project
    from model.selection import select_tests

    try:
        selection = select_tests(args.directories)
    except (OSError, ValueError) as error:
        print(f"No tests ran.\n{error}", file=sys.stderr)
        return 2

    return run_project(selection, args.directories)


if __name__ == "__main__":
    # -B prevents writes but Python can still read stale bytecode.
    with TemporaryDirectory() as cache:
        sys.pycache_prefix = cache
        sys.exit(main())
