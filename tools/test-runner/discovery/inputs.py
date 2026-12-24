import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path

from discovery.manifest_inputs import PrivateInput, check_file
from discovery.manifest_inputs import input_file
from discovery.paths import COMPONENTS, REPORT, SCENARIOS, TESTS
from discovery.paths import SELF_TESTS, is_fixture
from discovery.selection import links_to_excluded_file

RUNNER = Path("tools/test-runner")
LAUNCHERS = {Path("bin/run-tests"), TESTS / "run-tests.sh"}
CHUNK_BYTES = 64 * 1024
DOCS = Path("tools/agents/docs")
KNOWLEDGE = Path("documents/knowledge")
INSTRUCTIONS = KNOWLEDGE / ".agent-instructions"
EXCLUDED = {
    "__pycache__",
    "node_modules",
    "venv",
    "secrets",
    "experiments",
}
ARCHIVE_SUFFIXES = {
    ".py",
    ".sh",
    ".json",
    ".js",
    ".html",
    ".css",
    ".md",
    ".bash",
    ".zsh",
    ".1",
}


def suite_roots(path: Path):
    # Include helpers shared across the tool's test subdirectories.
    # Sibling agents have separate implementations and fixtures.
    for suite in (COMPONENTS, SCENARIOS):
        if path.parent == suite:
            return ()
        tools = suite / "tools"
        if not path.is_relative_to(tools):
            continue
        parts = path.parent.relative_to(tools).parts
        if not parts or parts == ("agents",):
            return ()
        tool = Path("tools") / parts[0]
        if parts[0] == "agents":
            tool /= parts[1]
        if tool == DOCS:
            return (suite / tool, tool, KNOWLEDGE)
        return (suite / tool, tool)

    if not path.is_relative_to(TESTS) or path.parent == TESTS:
        raise ValueError(f"{path}: expected a test suite")
    return (path.parent,)


def check_parents(path: Path) -> None:
    for folder in reversed(path.parents):
        if folder.is_symlink():
            raise ValueError(f"{path}: linked directory {folder}")


def excluded(path: Path) -> bool:
    if path == INSTRUCTIONS:
        return False
    name = path.name.casefold()
    return name.startswith(".") or name in EXCLUDED


def archive_files(directory: Path):
    # Source archives and disposable runner tests have no Git index.
    try:
        mode = directory.lstat().st_mode
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(mode):
        raise ValueError(f"{directory}: expected a local folder")

    for path in directory.iterdir():
        if excluded(path):
            continue
        if stat.S_ISDIR(path.lstat().st_mode):
            yield from archive_files(path)
        elif path.suffix.casefold() in ARCHIVE_SUFFIXES:
            yield path
        elif path.is_relative_to(TESTS) and "fixtures" in path.parts:
            yield path
        elif path == Path("tools/lab/adapters/runtime.txt"):
            yield path


def implicit_files(roots, optional):
    if not os.path.lexists(".git"):
        yield from optional
        for root in sorted(roots):
            check_parents(root)
            yield from archive_files(root)
        return

    # Limit Git to the selected trees. Hash the working files even
    # when their contents differ from the index.
    command = [
        "git",
        "--literal-pathspecs",
        "ls-files",
        "--cached",
        "-z",
        "--",
        *sorted(roots | optional),
    ]
    # Let Git locate this worktree's own index through its .git file.
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_")
    }
    listing = subprocess.run(
        command, capture_output=True, env=environment
    )
    if listing.returncode:
        raise OSError("Cannot list tracked test inputs with Git")
    for name in listing.stdout.split(b"\0"):
        if name:
            yield Path(os.fsdecode(name))


def include_implicit(path: Path) -> bool:
    if is_fixture(path):
        return False
    if any(excluded(part) for part in (*path.parents, path)):
        return False
    if path.is_relative_to(KNOWLEDGE):
        if path.suffix.casefold() != ".md":
            return False
        if path.is_relative_to(INSTRUCTIONS):
            # Only the compiler reads this specific hidden tree.
            check_file(path)
            return True

    # Discovery already excludes aliases of reserved suites.
    if path.is_relative_to(COMPONENTS) and path.match("test_*.py"):
        check_parents(path)
        excluded_roots = (SELF_TESTS.absolute(), SCENARIOS.absolute())
        if not path.is_symlink() and links_to_excluded_file(
            path, excluded_roots, scenario=False
        ):
            return False

    try:
        input_file(str(path))
    except PrivateInput:
        return False
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    return True


def digest(path: Path) -> str:
    check_parents(path)
    # Opening a pipe must never leave the runner waiting for data.
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            message = "expected a regular file with one link"
            raise ValueError(f"{path}: {message}")

        result = hashlib.sha256()
        while chunk := source.read(CHUNK_BYTES):
            result.update(chunk)

        current = path.lstat()
        if (
            not os.path.samestat(info, current)
            or info.st_ctime_ns != current.st_ctime_ns
        ):
            raise OSError(f"{path}: input changed while reading")
        return result.hexdigest()


def fingerprint(targets, *, allow_missing=False) -> dict[Path, str]:
    """Use the same plan at dispatch and finish with allow_missing."""
    required = set()
    optional = LAUNCHERS.copy()
    roots = {RUNNER}
    for target in targets:
        for path in (target.path, *target.inputs):
            try:
                input_file(str(path))
            except FileNotFoundError:
                if not allow_missing:
                    raise
            required.add(path)
        roots.update(suite_roots(target.path))
        for parent in target.path.parents:
            if parent != Path("."):
                optional.add(parent / "__init__.py")

    candidates = set(implicit_files(roots, optional))
    inventory = {}
    for path in sorted(required | candidates):
        try:
            if path not in required and not include_implicit(path):
                continue
            inventory[path] = digest(path)
        except FileNotFoundError:
            if not allow_missing and path in required:
                raise
    return inventory


def changes(before, after, *, targets=()) -> tuple[str, ...]:
    notices = []
    for path in sorted(before.keys() | after.keys()):
        if path not in before:
            notices.append(f"ADDED {path}")
        elif path not in after:
            notices.append(f"MISSING {path}")
        elif before[path] != after[path]:
            notices.append(f"CHANGED {path}")
        else:
            continue
        if targets:
            notices.extend(affected_tests(path, targets))
    return tuple(notices)


def affected_tests(path, targets):
    affected = []
    for target in targets:
        if path not in target.inputs:
            continue
        name = str(target.path)
        if target.case is not None:
            name += f"::{target.case}"
        affected.append(f"  Affected: {name}")
    return affected or ["  All selected tests affected."]


def inventory_bytes(before) -> bytes:
    files = {str(path): value for path, value in before.items()}
    text = json.dumps(files, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def private_directory(path: Path) -> None:
    for folder in (*reversed(path.parents), path):
        if folder.is_symlink():
            raise ValueError(f"{folder}: linked output directory")
        folder.mkdir(mode=0o700, exist_ok=True)


def check_run_id(run_id: str) -> None:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", run_id):
        raise ValueError("Expected a single run ID")


def stage(run_id: str, before) -> Path:
    """Reserve a fresh run directory and save its initial hashes."""
    check_run_id(run_id)
    runs = REPORT.parent / "runs"
    private_directory(runs)
    directory = runs / run_id
    directory.mkdir(mode=0o700)

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    lock = directory / "inputs.lock"
    with os.fdopen(os.open(lock, flags, 0o600), "wb") as stream:
        stream.write(inventory_bytes(before))
    return directory
