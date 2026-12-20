from pathlib import Path

# Purpose:
#   Find each project test once, including suites whose directory
#   names cannot be used in a Python import statement.

TESTS = Path("tests")
SELF_TESTS = TESTS / "test-runner"
EXCLUDED = {
    "__pycache__",
    "expected",
    "simulation",
    "results",
}


def select_tests(directories: list[str]) -> list[Path]:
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

    files = set()
    for directory in sorted(selected):
        if selected.isdisjoint(directory.parents):
            files.update(find_tests(directory))
    return sorted(files)


def find_tests(directory: Path):
    if directory.is_relative_to(SELF_TESTS):
        return
    if any(part.casefold() in EXCLUDED for part in directory.parts):
        return

    for path in directory.iterdir():
        # A link could lead back into self-tests or out of tests/.
        if path.is_symlink() or path.resolve() != path.absolute():
            continue

        if path.is_dir():
            yield from find_tests(path)
        elif path.match("test_*.py") and path.is_file():
            yield path
