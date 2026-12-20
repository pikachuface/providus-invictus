import argparse
import os
import posixpath
import re
import shlex
import sys
from pathlib import Path
from textwrap import fill

from discovery.paths import FIXTURE_FOLDERS, REPORT
from discovery.paths import REPOSITORY, SELF_TESTS, TESTS

MANUAL = "tools/test-runner/shell/run-tests.1"
REGENERATE = "PYTHONPATH=tools/test-runner python3 -B -m shell.cli"

DESCRIPTION = "Run test_*.py files with Python 3.9 or later."
DIRECTORIES = (
    "Choose directories under tests/ from the repository root. "
    "Run each test once. With no arguments, run all project tests."
)
DISCOVERY = (
    f"Skip folders named {', '.join(sorted(FIXTURE_FOLDERS))}, "
    f"plus {SELF_TESTS.as_posix()}/. "
    f"Project runs write {REPORT.as_posix()}."
)
MODES = {
    "--self-test": f"Run only the tests in {SELF_TESTS.as_posix()}/.",
    "--mock-test": "Preview synthetic results only.",
}
MODE_RULE = (
    "Use either mode alone. Both preserve the project report. "
    "Simulated failures are part of the preview."
)
HELP_FLAGS = ("-h", "--help")
HELP_TEXT = "Show this help and exit."
USAGE = " | ".join(["[DIRECTORY ...]", *MODES, *HELP_FLAGS])
EXIT_STATUS = (
    "Successful runs and previews exit with status 0. "
    "Failed runs and selections with no tests exit with status 1. "
    "Invalid arguments exit with status 2."
)


def launcher_commands() -> tuple[str, str]:
    # Keep the caller's spelling even after changing directories.
    launcher = os.environ.get("TEST_RUNNER_LAUNCHER", "")
    if launcher.endswith(".sh"):
        if "/" not in launcher:
            launcher = "./" + launcher
        folder = posixpath.dirname(launcher)
        manual = posixpath.normpath(f"{folder}/../{MANUAL}")
        if launcher.startswith("./") and not manual.startswith("../"):
            manual = "./" + manual
        return shlex.quote(launcher), "man " + shlex.quote(manual)

    if launcher.lower().endswith(".ps1"):
        command = powershell_word(launcher)
        if command.startswith("'"):
            command = "& " + command
        return command, ""

    options = ["-B", "-X", "utf8", sys.argv[0]]
    if os.name == "nt":
        words = [sys.executable, *options]
        return "& " + " ".join(map(powershell_word, words)), ""
    return shlex.join([sys.executable, *options]), ""


def powershell_word(path: str) -> str:
    if re.fullmatch(r"[\w./:\\-]+", path):
        return path
    return "'" + path.replace("'", "''") + "'"


def argument_parser() -> argparse.ArgumentParser:
    command, _ = launcher_commands()
    parser = argparse.ArgumentParser(
        prog=command,
        usage="%(prog)s " + USAGE,
        description=DESCRIPTION,
        epilog=f"{DISCOVERY} {MODE_RULE} {EXIT_STATUS}",
        allow_abbrev=False,
        add_help=False,
    )
    parser.add_argument(
        "directories",
        metavar="DIRECTORY",
        nargs="*",
        help=DIRECTORIES,
    )
    for mode, help_text in MODES.items():
        parser.add_argument(mode, action="store_true", help=help_text)
    # Check standalone modes before granting a successful help exit.
    parser.add_argument(
        *HELP_FLAGS,
        action="store_true",
        default=argparse.SUPPRESS,
        help=HELP_TEXT,
    )
    return parser


def parse_arguments() -> argparse.Namespace:
    parser = argument_parser()
    args = parser.parse_args()
    if args.self_test and args.mock_test:
        parser.error("Use --self-test or --mock-test alone.")
    if args.self_test or args.mock_test:
        mode = "--self-test" if args.self_test else "--mock-test"
        if args.directories:
            parser.error(f"{mode} cannot take directories.")
        if sys.argv[1:] != [mode]:
            parser.error(f"Use {mode} alone.")
    if "help" in args:
        parser.print_help()
        parser.exit()
    return args


def display_directory(directory: str) -> str:
    path = (REPOSITORY / directory).resolve()
    home = Path.home()
    if path.is_relative_to(home):
        path = Path("~") / path.relative_to(home)
    return path.as_posix().rstrip("/") + "/"


def print_empty_selection(directories: list[str]) -> None:
    print("ZERO TESTS were found under:")
    for directory in directories or [str(TESTS)]:
        print(f"  {display_directory(directory)}")

    command, manual = launcher_commands()
    print("\nHelp")
    for flag in HELP_FLAGS:
        print(f"  {command} {flag}")
    if manual:
        print(f"  {manual}")
    print("\nRun the runner's own tests")
    print(f"  {command} --self-test")


def print_problem(message: str) -> None:
    print(message, file=sys.stderr)


def print_preview_header() -> None:
    print("MOCK PREVIEW   All results are simulated.\n")
    print_empty_selection([])
    print()


def print_preview_footer() -> None:
    print("Preview complete. No tests ran or reports changed.")


def man_text(text: str) -> str:
    source_width = 70
    wrapped = fill(
        text.replace("-", r"\-"),
        width=source_width,
        break_on_hyphens=False,
    )
    # A wrapped line starting with . or ' is a roff command.
    return re.sub(r"(?m)^(?=[.'])", r"\\&", wrapped)


def render_man_page() -> str:
    lines = [
        r'.\" Regenerate from the repository root with',
        rf'.\" {REGENERATE}',
        ".TH RUN-TESTS 1",
        ".nh",
        ".ad l",
        ".SH NAME",
        r"run\-tests.sh \- run local project tests",
        ".SH SYNOPSIS",
        r".B tests/run\-tests.sh",
        man_text(USAGE),
        ".SH DESCRIPTION",
        man_text(DESCRIPTION),
        man_text(DIRECTORIES),
        ".PP",
        man_text(DISCOVERY),
        ".SH OPTIONS",
        man_text(MODE_RULE),
    ]
    for mode, help_text in MODES.items():
        lines.extend([".TP", ".B " + man_text(mode)])
        lines.append(man_text(help_text))
    lines.extend([
        ".TP",
        ".B " + man_text(", ".join(HELP_FLAGS)),
        man_text(HELP_TEXT),
        ".SH EXIT STATUS",
        man_text(EXIT_STATUS),
    ])
    return "\n".join(lines) + "\n"


def render_completions() -> dict[str, str]:
    from shell.completion import completion_files

    flags = {**MODES, **dict.fromkeys(HELP_FLAGS, HELP_TEXT)}
    return completion_files(flags, REGENERATE)


if __name__ == "__main__":
    page = REPOSITORY / MANUAL
    page.write_bytes(render_man_page().encode("utf-8"))
    folder = page.parent / "completions"
    folder.mkdir(exist_ok=True)
    for name, source in render_completions().items():
        (folder / name).write_bytes(source.encode("utf-8"))
