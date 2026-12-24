from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[3]
TESTS = Path("tests")
COMPONENTS = TESTS / "components"
SELF_TESTS = COMPONENTS / "tools/test-runner"
SCENARIOS = TESTS / "scenarios"
REPORT = Path(".cache/test-runner/overview.md")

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


def local_files(directory: Path):
    # iterdir reports inaccessible folders instead of hiding them.
    for path in directory.iterdir():
        if path.is_symlink():
            continue
        if path.is_dir():
            yield from local_files(path)
        elif path.is_file():
            yield path


def module_name(path: Path) -> str:
    parts = path.with_suffix("").parts
    if any("." in part for part in parts):
        raise ValueError(f"{path}: remove dots before the .py suffix")
    return ".".join(parts)
