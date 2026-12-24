import argparse
import os
import posixpath
import re
import shlex
import sys
from pathlib import Path
from textwrap import fill

from discovery.paths import COMPONENTS, FIXTURE_FOLDERS, REPORT
from discovery.paths import REPOSITORY, SCENARIOS, SELF_TESTS, TESTS

LAUNCHERS = ("bin/run-tests", "tests/run-tests.sh")
LAUNCHER_NAMES = tuple(posixpath.basename(path) for path in LAUNCHERS)
MANUAL = "tools/test-runner/shell/run-tests.1"
REGENERATE = "PYTHONPATH=tools/test-runner python3 -B -m shell.cli"

DESCRIPTION = "Run test_*.py files with Python 3.9 or later."
DIRECTORIES = (
    f"Choose directories under {COMPONENTS.as_posix()}/ from the "
    f"repository root. With no arguments or {TESTS.as_posix()}/, "
    "run all component tests. Put --scenarios first to select "
    f"directories under {SCENARIOS.as_posix()}/ instead. "
    "Overlapping directories run each test once."
)
DISCOVERY = (
    f"Skip folders named {', '.join(sorted(FIXTURE_FOLDERS))}. "
    f"Component runs exclude {SELF_TESTS.as_posix()}/ and "
    f"{SCENARIOS.as_posix()}/ even when selected directly. "
    "Mixing component and scenario directories is invalid. "
    "Check manifest.json in each selected folder before importing "
    "tests. Component and scenario runs cache the latest report at "
    f"{REPORT.as_posix()} and archive results in "
    ".local/test-results/<id>/."
)
MODES = {
    "--verify": "Check all manifests without importing tests.",
    "--scenarios": "Run selected scenarios or all. May run VMs.",
    "--self-test": f"Run {SELF_TESTS.as_posix()}/.",
    "--mock-test": "Preview synthetic results only.",
}
MODE_RULE = (
    "Use --scenarios alone to run all scenarios. "
    "Select local directories without symlinks or '..'. "
    "The runner checks available RAM and storage before running "
    "scenarios. Non-interactive runs stop on shortages. "
    "Choosing to skip affected scenarios marks the run INCOMPLETE. "
    "Use --verify, --self-test and --mock-test alone. "
    "Verification covers components, runner "
    "self-tests and scenarios without checking host resources. "
    "Verification, self-tests and previews "
    "preserve the project report. "
    "Simulated failures are part of the preview."
)
HELP_FLAGS = ("-h", "--help")
HELP_TEXT = "Show this help and exit."
DIRECTORY_USAGE = "[DIRECTORY ...]"
MODE_USAGE = {flag: flag for flag in MODES}
MODE_USAGE["--scenarios"] = f"--scenarios {DIRECTORY_USAGE}"
USAGE = " | ".join([
    DIRECTORY_USAGE,
    *MODE_USAGE.values(),
    *HELP_FLAGS,
])
EXIT_STATUS = (
    "Success and previews exit with status 0. "
    "Failed checks, empty selections and INCOMPLETE runs exit "
    "with status 1. "
    "Invalid arguments exit with status 2."
)


def launcher_commands() -> tuple[str, str]:
    # Keep the caller's spelling even after changing directories.
    launcher = os.environ.get("TEST_RUNNER_LAUNCHER", "")
    name = posixpath.basename(launcher)
    if name in LAUNCHER_NAMES or name.endswith(".sh"):
        if "/" not in launcher:
            launcher = "./" + launcher
        folder = posixpath.dirname(launcher)
        manual = posixpath.normpath(f"{folder}/../{MANUAL}")
        if launcher.startswith("./") and not manual.startswith("../"):
            manual = "./" + manual
        return shlex.quote(launcher), "man " + shlex.quote(manual)

    command = [sys.executable, "-B", "-X", "utf8", sys.argv[0]]
    return shlex.join(command), ""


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
    for mode in MODES:
        if mode not in sys.argv[1:]:
            continue
        if mode == "--scenarios":
            if sys.argv[1:] != [mode, *args.directories]:
                parser.error(f"Use {mode} first, then directories.")
            continue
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
    for directory in directories or [str(COMPONENTS)]:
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
    names = ", ".join(LAUNCHER_NAMES)
    lines = [
        r'.\" Regenerate from the repository root with',
        rf'.\" {REGENERATE}',
        ".TH RUN-TESTS 1",
        ".nh",
        ".ad l",
        ".SH NAME",
        man_text(f"{names} - run local project tests"),
        ".SH SYNOPSIS",
    ]
    for launcher in LAUNCHERS:
        lines.extend([".B " + man_text(launcher), man_text(USAGE)])
        lines.append(".br")
    lines.extend([
        ".SH DESCRIPTION",
        man_text(DESCRIPTION),
        man_text(DIRECTORIES),
        ".PP",
        man_text(DISCOVERY),
        ".SH OPTIONS",
        man_text(MODE_RULE),
    ])
    for mode, help_text in MODES.items():
        lines.extend([".TP", ".B " + man_text(MODE_USAGE[mode])])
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
    return completion_files(flags, REGENERATE, LAUNCHER_NAMES)


if __name__ == "__main__":
    page = REPOSITORY / MANUAL
    page.write_bytes(render_man_page().encode("utf-8"))
    folder = page.parent / "completions"
    folder.mkdir(exist_ok=True)
    for name, source in render_completions().items():
        (folder / name).write_bytes(source.encode("utf-8"))
