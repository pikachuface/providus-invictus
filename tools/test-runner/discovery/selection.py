from dataclasses import dataclass, field
from pathlib import Path

from discovery.paths import REPORT_DIRECTORY, SELF_TESTS, TESTS
from discovery.paths import is_fixture, self_test_files

# Purpose:
#   Find each project test once, including suites whose directory
#   names cannot be used in a Python import statement.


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
    if is_fixture(directory):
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
            continue
        if not path.match("test_*.py") or not path.is_file():
            continue

        try:
            if links_to_self_test(path):
                continue
            check_package_files(path)
        except OSError as error:
            selection.errors[path] = str(error)
            continue
        selection.files.append(path)


def check_package_files(path: Path) -> None:
    # Python imports each parent package before the test module.
    for folder in path.parents:
        if folder == Path("."):
            break
        package = folder / "__init__.py"
        if not package.is_file():
            continue
        if package.is_symlink() or links_to_self_test(package):
            raise OSError(f"{package}: use a local package file")


def links_to_self_test(path: Path) -> bool:
    if path.stat().st_nlink == 1:
        return False

    return any(path.samefile(test) for test in self_test_files())
