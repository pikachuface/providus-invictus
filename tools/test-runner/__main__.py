import argparse
import os
import sys
import unittest
from tempfile import TemporaryDirectory

from runner import REPORT, REPORT_DIRECTORY, REPOSITORY, SELF_TESTS
from runner import is_fixture, module_name

# Purpose:
#   Give both launchers the same arguments and exit status.


def run_self_tests() -> int:
    if not SELF_TESTS.is_dir():
        print(f"Restore the missing {SELF_TESTS}/", file=sys.stderr)
        return 1

    names = []
    for path in sorted(SELF_TESTS.rglob("test_*.py")):
        if path.is_file() and not is_fixture(path):
            names.append(module_name(path))

    suite = unittest.TestLoader().loadTestsFromNames(names)
    if not suite.countTestCases():
        print(f"No tests found in {SELF_TESTS}/", file=sys.stderr)
        return 1

    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="run-tests",
        description="Run test_*.py files with Python 3.9 or later.",
        epilog=(
            "Paths start at the repository root. Skip expected, "
            "simulation and __pycache__ folders, "
            f"{REPORT_DIRECTORY}/ and {SELF_TESTS}/. "
            f"Project runs write {REPORT}. "
            "An empty selection exits with status 1."
        ),
        allow_abbrev=False,
    )
    parser.add_argument(
        "directories",
        nargs="*",
        help="Directories under tests/. Default: all project tests.",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help=f"Run only {SELF_TESTS}/. Use without directories.",
    )
    args = parser.parse_args()

    os.chdir(REPOSITORY)
    sys.path.insert(1, str(REPOSITORY))

    if args.self_test:
        if args.directories:
            parser.error("--self-test cannot take directories.")
        return run_self_tests()

    # Keep self-tests available if the project runner cannot import.
    from runner.run_project import run_project
    from runner.selection import select_tests

    try:
        selection = select_tests(args.directories)
    except (OSError, ValueError) as error:
        parser.error(f"No tests ran.\n{error}")

    # -B prevents writes but Python can still read stale bytecode.
    with TemporaryDirectory() as cache:
        sys.pycache_prefix = cache
        return run_project(selection)


if __name__ == "__main__":
    sys.exit(main())
