import os
import sys
from tempfile import TemporaryDirectory

from discovery.paths import REPOSITORY
from shell.cli import parse_arguments

# Purpose:
#   Keep arguments and exit status consistent for the shell
#   launcher and direct Python invocations.


def main() -> int:
    args = parse_arguments()

    os.chdir(REPOSITORY)
    sys.path.insert(1, str(REPOSITORY))

    if args.verify:
        from execution.verification import verify

        return verify()

    if args.mock_test:
        from execution.preview import show_preview

        show_preview()
        return 0

    # -B prevents writes but Python can still read stale bytecode.
    try:
        cache = TemporaryDirectory(dir=sys.pycache_prefix)
    except OSError:
        # A read-only checkout can still run the self-tests.
        sys.dont_write_bytecode = True
        cache = TemporaryDirectory()

    with cache as directory:
        sys.pycache_prefix = directory
        return run_suites(args)


def run_suites(args) -> int:
    from discovery.suites import use_local_tests

    use_local_tests()
    if args.self_test:
        from execution.self_tests import run_self_tests

        return run_self_tests()

    # Keep self-tests available if the project runner cannot import.
    from execution.project import run_project

    return run_project(args.directories, scenarios=args.scenarios)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # A pager can close the preview before the final row.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        sys.exit(1)
