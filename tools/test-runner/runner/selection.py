from dataclasses import dataclass, field
from pathlib import Path

from . import REPORT_DIRECTORY, SELF_TESTS, TESTS

# Purpose:
#   Find each project test once, including suites whose directory
#   names cannot be used in a Python import statement.

EXCLUDED = {
    "__pycache__",
    "expected",
    "simulation",
}


@dataclass
class Selection:
    files: list[Path] = field(default_factory=list)
    errors: dict[Path, str] = field(default_factory=dict)


def select_tests(directories: list[str]) -> Selection:
    root = Path.cwd()
    selected = set()
    errors = []

    for argument in directories or [str(TESTS)]:
        try:
            path = Path(argument).resolve(strict=True)
        except (OSError, RuntimeError) as error:
            errors.append(f"{argument}: {error}")
            continue

        if not path.is_relative_to(root / TESTS) or not path.is_dir():
            errors.append(f"{argument}: expected a folder in tests/")
            continue
        selected.add(path.relative_to(root))

    if errors:
        raise ValueError("\n".join(errors))

    runner_folder = SELF_TESTS.resolve()
    selection = Selection()
    for directory in sorted(selected):
        if any(parent in selected for parent in directory.parents):
            continue
        find_tests(directory, runner_folder, selection)

    selection.files.sort()
    return selection


def find_tests(
    directory: Path,
    runner_folder: Path,
    selection: Selection,
):
    if directory.absolute().is_relative_to(runner_folder):
        return
    if directory.is_relative_to(REPORT_DIRECTORY):
        return
    if any(part.casefold() in EXCLUDED for part in directory.parts):
        return

    try:
        paths = list(directory.iterdir())
    except OSError as error:
        selection.errors[directory] = str(error)
        return

    for path in paths:
        # A link could lead back into self-tests or out of tests/.
        if path.is_symlink() or path.resolve() != path.absolute():
            continue

        if path.is_dir():
            find_tests(path, runner_folder, selection)
        elif path.match("test_*.py") and path.is_file():
            if not links_to_self_test(path):
                selection.files.append(path)


def links_to_self_test(path: Path) -> bool:
    if path.stat().st_nlink == 1:
        return False

    return any(
        path.samefile(test)
        for test in SELF_TESTS.rglob("test_*.py")
    )
