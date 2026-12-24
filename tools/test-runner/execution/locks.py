"""Coordinate cooperating runners that share a stable user home.

Worktrees and terminals must use the same HOME. Changing HOME creates
a separate lock namespace, as used by disposable test checkouts.
Process death releases flock ownership but leaves pending markers.
"""

import fcntl
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from pathlib import Path


PROJECT = "magnum-opus"
LABEL_LENGTH = 140
OWNER_BYTES = 8192
PRIVATE_DIRECTORY = 0o700
PRIVATE_FILE = 0o600
_descriptors = set()


class LockError(RuntimeError):
    """The runner cannot establish exclusive ownership."""


def _drop_inherited_descriptors():
    # A fork without exec must not extend a killed runner's locks.
    for descriptor in _descriptors:
        os.close(descriptor)
    _descriptors.clear()


os.register_at_fork(after_in_child=_drop_inherited_descriptors)


def _identity(target):
    path = target.path
    if path.is_absolute() or ".." in path.parts or not path.name:
        raise ValueError(f"Expected a repository path, got {path!r}")
    if target.case is None:
        return str(path), ""
    if not isinstance(target.case, str) or not target.case:
        raise ValueError(f"Missing scenario case for {path}")
    return str(path), target.case


def _key(path, case):
    # Sanitising or shortening the label must never merge two tests.
    name = f"{path}-{case}" if case else path
    label = re.sub(r"[^a-zA-Z0-9._-]", "-", name)
    identity = f"{path}\0{case}".encode("utf-8")
    digest = sha256(identity).hexdigest()
    return f"{PROJECT}-{label[:LABEL_LENGTH]}-{digest}"


def _lock_directories():
    home = Path.home()
    if not home.is_absolute():
        raise LockError("Expected an absolute home directory")
    state = home / ".local/state" / PROJECT
    cache = home / ".cache" / PROJECT

    # A link into the cache would make cleanup evidence disposable.
    # Check both paths before creating either directory.
    for root in (state, cache):
        path = home
        for part in root.relative_to(home).parts:
            path = path / part
            if path.is_symlink():
                raise LockError(f"Redirected lock directory: {path}")

    return _private_directory(state), _private_directory(cache)


def _private_directory(path):
    path.mkdir(mode=PRIVATE_DIRECTORY, exist_ok=True, parents=True)
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != PRIVATE_DIRECTORY
    ):
        raise LockError(f"Expected a private folder (0700): {path}")
    return path


@contextmanager
def _open(path, flags):
    pid = os.getpid()
    flags |= os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    descriptor = os.open(path, flags, PRIVATE_FILE)
    _descriptors.add(descriptor)
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != PRIVATE_FILE
            or not os.path.samestat(info, path.lstat())
        ):
            raise LockError(f"Expected a private file (0600): {path}")
        yield descriptor
    finally:
        if os.getpid() == pid:
            _descriptors.remove(descriptor)
            os.close(descriptor)


def _write(descriptor, owner):
    data = owner.encode("utf-8")
    if len(data) > OWNER_BYTES:
        raise LockError("Owner record too long")
    if os.write(descriptor, data) != len(data):
        raise LockError("Incomplete owner record")
    os.ftruncate(descriptor, len(data))


def _read(descriptor):
    data = os.read(descriptor, OWNER_BYTES + 1)
    return data.decode("utf-8", "replace") or "owner registering"


def _acquire(stack, path, test, owner):
    flags = os.O_CREAT | os.O_RDWR
    descriptor = stack.enter_context(_open(path, flags))
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        # A previous record can outlive the flock that wrote it.
        record = _read(descriptor)
        raise LockError(
            f"{test} is locked. Last owner record (may be stale): "
            f"{record}"
        ) from error

    if not os.path.samestat(os.fstat(descriptor), path.lstat()):
        raise LockError(f"Lock replaced during acquisition: {path}")
    _write(descriptor, owner)


def _unconfirmed(marker, owner):
    return LockError(
        f"Scenario cleanup unconfirmed for {owner}. "
        f"Verify disposal before removing {marker}."
    )


def _require_cleanup(state):
    for marker in state.iterdir():
        if marker.suffix != ".pending":
            continue
        with _open(marker, os.O_RDONLY) as descriptor:
            owner = _read(descriptor)
        raise _unconfirmed(marker, owner)


class _Lease:
    def __init__(self, scenarios):
        self._pid = os.getpid()
        self._scenarios = scenarios
        self._pending = {}

    def _check_owner(self):
        if self._pid != os.getpid():
            raise LockError("Only the active scheduler owns cleanup")

    def reserve(self, target):
        """Record a reservation before starting the worker."""
        self._check_owner()
        identity = _identity(target)
        if identity not in self._scenarios:
            raise LockError(f"Scenario unavailable: {identity}")
        if identity in self._pending:
            raise LockError(f"Cleanup pending for {identity}")
        marker, record = self._scenarios[identity]

        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        with _open(marker, flags) as descriptor:
            _write(descriptor, record)
            original = os.fstat(descriptor)
            self._pending[identity] = marker, record, original

    def confirm_cleanup(self, target):
        """Call only after confirming disposal or no launch."""
        self._check_owner()
        identity = _identity(target)
        if identity not in self._pending:
            raise LockError(f"No pending cleanup for {identity}")
        marker, record, original = self._pending[identity]
        with _open(marker, os.O_RDONLY) as descriptor:
            unchanged = _read(descriptor) == record
            if not unchanged or not os.path.samestat(
                original, marker.lstat()
            ):
                raise LockError(f"Changed cleanup marker: {marker}")
            marker.unlink()
        del self._pending[identity]

    def _require_finished(self):
        for marker, record, _ in self._pending.values():
            raise _unconfirmed(marker, record)


@contextmanager
def hold(targets, run_id):
    """Acquire the entire selection before importing any suite."""
    identities = sorted({_identity(item) for item in targets})
    if not identities:
        yield None
        return

    state, cache = _lock_directories()
    owner = f"run {run_id} (PID {os.getpid()})"

    with ExitStack() as stack:
        def acquire(key, test, record):
            # Keep ownership even if someone clears the entire cache.
            _acquire(stack, state / f"{key}.owner", test, record)
            _acquire(stack, cache / f"{key}.lock", test, record)

        scenarios = {}
        for path, case in identities:
            test = f"{path}::{case}" if case else path
            key = _key(path, case)
            record = f"{owner} for {test}"
            acquire(key, test, record)
            if case:
                marker = state / f"{key}.pending"
                scenarios[path, case] = marker, record

        if scenarios:
            _, first = next(iter(scenarios.values()))
            scheduler = f"{PROJECT}-scheduler"
            acquire(scheduler, "scenario scheduler", first)
            _require_cleanup(state)

        lease = _Lease(scenarios)
        try:
            yield lease
            lease._require_finished()
        finally:
            lease._pid = None
