from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]
TESTS = Path("tests")
SELF_TESTS = TESTS / "test-runner"
REPORT_DIRECTORY = TESTS / "results"
REPORT = REPORT_DIRECTORY / "overview.md"

FIXTURE_FOLDERS = {
    "__pycache__",
    "expected",
    "simulation",
}


def is_fixture(path: Path) -> bool:
    for part in path.parts:
        if part.casefold() in FIXTURE_FOLDERS:
            return True
    return False


def self_test_files(directory: Path = SELF_TESTS):
    # iterdir reports inaccessible folders instead of hiding them.
    for path in sorted(directory.iterdir()):
        if path.is_symlink() or is_fixture(path):
            continue
        if path.is_dir():
            yield from self_test_files(path)
        elif path.match("test_*.py") and path.is_file():
            yield path


def module_name(path: Path) -> str:
    parts = path.with_suffix("").parts
    if any("." in part for part in parts):
        raise ValueError(f"{path}: remove dots before the .py suffix")
    return ".".join(parts)
