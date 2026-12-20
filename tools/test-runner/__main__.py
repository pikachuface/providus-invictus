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

    if args.mock_test:
        from execution.preview import show_preview

        show_preview()
        return 0

    from discovery.suites import use_local_tests

    use_local_tests()
    if args.self_test:
        from execution.self_tests import run_self_tests

        return run_self_tests()

    # Keep self-tests available if the project runner cannot import.
    from execution.project import run_project

    return run_project(args.directories)


if __name__ == "__main__":
    # -B prevents writes but Python can still read stale bytecode.
    with TemporaryDirectory() as cache:
        sys.pycache_prefix = cache
        try:
            sys.exit(main())
        except BrokenPipeError:
            # A pager can close the preview before the final row.
            with open(os.devnull, "w") as sink:
                os.dup2(sink.fileno(), sys.stdout.fileno())
            sys.exit(1)
