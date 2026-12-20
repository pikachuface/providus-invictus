import argparse
import os
import sys
import unittest
from pathlib import Path

from runner import SELF_TESTS

# Purpose:
#   Give both launchers the same arguments and exit status.


def run_self_tests() -> int:
    if not SELF_TESTS.is_dir():
        print(f"Restore the missing {SELF_TESTS}/", file=sys.stderr)
        return 1

    suite = unittest.TestLoader().discover(
        start_dir=str(SELF_TESTS),
        pattern="test_*.py",
    )
    if not suite.countTestCases():
        print(f"No tests found in {SELF_TESTS}/", file=sys.stderr)
        return 1

    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="run-tests",
        description="Run project tests from the repository root.",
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

    repository = Path(__file__).resolve().parents[2]
    os.chdir(repository)
    sys.path.insert(1, str(repository))

    if args.self_test:
        if args.directories:
            parser.error("--self-test cannot take directories.")
        return run_self_tests()

    # Keep self-tests available if the project runner cannot import.
    from runner.run_project import run_project
    from runner.selection import select_tests

    try:
        files = select_tests(args.directories)
    except (OSError, ValueError) as error:
        parser.error(f"No tests ran.\n{error}")

    return run_project(files)


if __name__ == "__main__":
    sys.exit(main())
