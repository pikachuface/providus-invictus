import json
import os
import stat
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns
from typing import Optional

from discovery.inputs import changes, check_parents, check_run_id
from discovery.inputs import fingerprint, inventory_bytes
from discovery.inputs import private_directory, stage
from reporting.markdown_report import render_markdown
from results.result_tree import UNSUCCESSFUL, ResultItem

HISTORY = Path(".local/test-results")
FINAL_OUTCOMES = {
    "PASS",
    "FAIL",
    "ERROR",
    "INCOMPLETE",
    "NO TESTS",
}


@dataclass(frozen=True)
class Run:
    directory: Path
    targets: tuple
    planned: tuple[dict, ...]
    before: dict[Path, str]
    previous_id: Optional[str]
    notices: tuple[str, ...]


def planned_case(target):
    case = {
        "path": str(target.path),
        "case": target.case,
        "memory_mib": target.memory_mib,
        "storage_mib": target.storage_mib,
    }
    if target.guest_disk_mib:
        case["guest_disk_mib"] = target.guest_disk_mib
    return case


def begin(targets, run_id: str, *, before=None) -> Run:
    """Snapshot the entire plan, including cases the user may skip."""
    check_run_id(run_id)
    destination = HISTORY / run_id
    check_parents(destination)
    check_destination(destination)

    targets = tuple(targets)
    planned = tuple(planned_case(target) for target in targets)
    previous_id, previous = previous_inputs(planned)
    if before is None:
        before = fingerprint(targets)
    directory = stage(run_id, before)
    notices = changes(previous, before) if previous_id else ()
    return Run(
        directory, targets, planned, before, previous_id, notices
    )


def read_evidence(path: Path) -> bytes:
    check_parents(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"{path}: expected a local history file")
    return path.read_bytes()


def identities(planned):
    return sorted((item["path"], item["case"]) for item in planned)


def metadata_checksum(results):
    # Detect accidental edits, including a changed case in one file.
    text = json.dumps(results, sort_keys=True, allow_nan=False)
    return sha256(text.encode("utf-8")).hexdigest()


def reported_files(tree, parent=Path()):
    label = tree["label"]
    path = parent / label
    if not label.endswith("/"):
        yield str(path)
        return
    for child in tree["children"]:
        yield from reported_files(child, path)


def previous_inputs(planned):
    # Compare exact selections, independent of order or run ID.
    # A damaged archive must never prevent a fresh run.
    selected = identities(planned)
    latest = 0
    previous_id = None
    previous = {}
    if not HISTORY.exists():
        return previous_id, previous

    for directory in HISTORY.iterdir():
        if directory.name.startswith(".") or directory.is_symlink():
            continue
        try:
            metadata = read_evidence(directory / "results.json")
            data = json.loads(metadata)
            finished = data["finished_ns"]
            if type(finished) is not int or finished <= latest:
                continue
            if data["run_id"] != directory.name:
                continue
            if data["outcome"] not in FINAL_OUTCOMES:
                continue
            if data["outcome"] == "INCOMPLETE":
                continue
            if identities(data["planned"]) != selected:
                continue
            checksum = data.pop("metadata_sha256")
            if metadata_checksum(data) != checksum:
                continue

            lock = read_evidence(directory / "inputs.lock")
            report = read_evidence(directory / "overview.md")
            if sha256(lock).hexdigest() != data["inputs_sha256"]:
                continue
            if sha256(report).hexdigest() != data["overview_sha256"]:
                continue
            files = json.loads(lock)
            if not isinstance(files, dict):
                continue
            paths = {path for path, case in selected}
            if not paths.issubset(files):
                continue
            if not paths.issubset(reported_files(data["tree"])):
                continue
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
        ):
            continue

        latest = finished
        previous_id = directory.name
        previous = {Path(key): value for key, value in files.items()}

    return previous_id, previous


def incomplete_tree(tree, user_skips, input_changes):
    """Keep terminal, cached and archived decisions together."""
    messages = list(tree.messages)
    details = ("Run outcome: INCOMPLETE", *user_skips, *input_changes)
    for detail in details:
        if detail not in messages:
            messages.append(detail)
    return replace(tree, messages=messages)


def finish(
    run: Run,
    tree: ResultItem,
    *,
    outcome: str,
    user_skips=(),
    input_changes=None,
) -> Path:
    """Pass skip messages and final change notices as strings.

    Supply the recheck used to decide the exit status. If omitted,
    repeat it here before accepting a successful result.
    """
    if input_changes is None:
        after = fingerprint(run.targets, allow_missing=True)
        input_changes = changes(run.before, after)
    user_skips = tuple(user_skips)
    input_changes = tuple(input_changes)
    status = tree.summary()
    if outcome not in FINAL_OUTCOMES:
        raise ValueError(f"Expected a final outcome, got {outcome}")
    if outcome == "PASS":
        if user_skips or input_changes or status in UNSUCCESSFUL:
            raise ValueError("Cannot pass a failed or incomplete run")
        if status in ("NO TESTS", "BLOCKED"):
            raise ValueError("Cannot pass without executed tests")

    source = run.directory / "inputs.lock"
    lock = read_evidence(source)
    if lock != inventory_bytes(run.before):
        raise ValueError(f"{source}: staged input hashes changed")

    if outcome == "INCOMPLETE":
        tree = incomplete_tree(tree, user_skips, input_changes)
    report = render_markdown(tree).encode("utf-8")
    results = {
        "run_id": run.directory.name,
        "finished_ns": time_ns(),
        "outcome": outcome,
        "planned": run.planned,
        "user_skips": user_skips,
        "input_changes": input_changes,
        "previous_id": run.previous_id,
        "notices": run.notices,
        "inputs_sha256": sha256(lock).hexdigest(),
        "overview_sha256": sha256(report).hexdigest(),
        "tree": asdict(tree),
    }
    results["metadata_sha256"] = metadata_checksum(results)
    text = json.dumps(results, indent=2, allow_nan=False)
    files = {
        "inputs.lock": lock,
        "results.json": (text + "\n").encode("utf-8"),
        "overview.md": report,
    }
    destination = HISTORY / run.directory.name
    publish(destination, files)

    # History is already complete. Leave unrelated cache files alone.
    try:
        source.unlink()
        run.directory.rmdir()
    except OSError:
        pass
    return destination


def check_destination(destination: Path) -> None:
    if os.path.lexists(destination):
        raise FileExistsError(f"{destination}: run already exists")


def publish(destination: Path, files: dict[str, bytes]) -> None:
    private_directory(HISTORY)
    # The cache can be on another filesystem. Rename only here.
    with TemporaryDirectory(dir=HISTORY, prefix=".") as temporary:
        staged = Path(temporary) / "complete"
        staged.mkdir(mode=0o700)
        for name, content in files.items():
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            descriptor = os.open(staged / name, flags, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)

        check_destination(destination)
        staged.rename(destination)
