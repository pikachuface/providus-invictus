from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from execution.linux_capacity import (
    RESULTS_MIB,
    STAGING_MIB,
    Capacity,
    CapacityError,
    probe,
)

if TYPE_CHECKING:
    from discovery.manifests import Target


@dataclass(frozen=True)
class Peak:
    path: Path
    memory_mib: int
    storage_mib: int
    guest_disk_mib: int

    @property
    def shared_storage_mib(self):
        return _shared_storage_mib(self)


def _shared_storage_mib(request):
    return request.storage_mib + request.guest_disk_mib


def peak(admitted) -> Peak:
    """Reserve guest disks alongside scratch until worker exit."""
    cases = tuple(admitted)
    if not cases:
        raise ValueError("Expected at least one admitted case")
    return Peak(
        path=cases[0].path,
        memory_mib=max(case.memory_mib for case in cases),
        storage_mib=max(case.storage_mib for case in cases),
        guest_disk_mib=max(case.guest_disk_mib for case in cases),
    )


@dataclass(frozen=True)
class Shortage:
    resource: str
    required_mib: int
    available_mib: int

    def __str__(self):
        return (
            f"NOT ENOUGH {self.resource} "
            f"(required {self.required_mib} MiB, "
            f"available {self.available_mib} MiB)"
        )


@dataclass(frozen=True)
class Skipped:
    target: Target
    shortages: tuple[Shortage, ...]

    @property
    def message(self):
        reasons = ", ".join(map(str, self.shortages))
        return f"SKIPPED BY USER - {reasons}"


@dataclass(frozen=True)
class Preflight:
    capacity: Capacity | None
    ready: tuple[Target, ...] = ()
    skipped: tuple[Skipped, ...] = ()
    stopped: bool = False
    diagnostics: tuple[str, ...] = ()

    @property
    def incomplete(self):
        """The caller reports INCOMPLETE and exits with status 1."""
        return self.stopped or bool(self.skipped)


def _report_shortages(capacity):
    yield from capacity.inode_shortages
    if capacity.staging_mib < STAGING_MIB:
        yield Shortage(
            "STAGING DISK SPACE", STAGING_MIB, capacity.staging_mib
        )
    if capacity.results_mib < RESULTS_MIB:
        yield Shortage(
            "RESULTS DISK SPACE", RESULTS_MIB, capacity.results_mib
        )


def _shared_shortages(required, available):
    if required > available:
        yield Shortage(
            "SHARED SCRATCH AND GUEST DISK SPACE",
            required,
            available,
        )


def _shortages(target, capacity, running=()):
    memory = capacity.memory_mib
    memory -= sum(worker.memory_mib for worker in running)
    if target.memory_mib > memory:
        yield Shortage("RAM", target.memory_mib, memory)

    # A read-only guest bind cannot use writable scratch space.
    if capacity.guest_shares_scratch and capacity.guest_disk_mib > 0:
        required = _shared_storage_mib(target)
        available = capacity.storage_mib
        available -= sum(map(_shared_storage_mib, running))
        yield from _shared_shortages(required, available)
        return

    storage = capacity.storage_mib
    storage -= sum(worker.storage_mib for worker in running)
    if target.storage_mib > storage:
        yield Shortage("STORAGE", target.storage_mib, storage)

    guest = capacity.guest_disk_mib
    guest -= sum(worker.guest_disk_mib for worker in running)
    if target.guest_disk_mib > guest:
        yield Shortage(
            "GUEST DISK SPACE", target.guest_disk_mib, guest
        )


def _choice(stdin, stderr, *, allow_skip):
    prompt = "Type recheck or stop."
    if allow_skip:
        prompt = (
            "Type recheck, stop or skip. "
            "Choosing skip omits all listed targets."
        )

    while True:
        print(prompt, file=stderr, flush=True)
        try:
            answer = stdin.readline().strip().lower()
        except (EOFError, OSError):
            return "stop"
        if not answer or answer in ("stop", "recheck"):
            return answer or "stop"
        if allow_skip and answer == "skip":
            return answer


def _check_targets(targets, capacity):
    # A case that cannot run on its own will leave no disks behind.
    checked = []
    retained = {}
    for target in targets:
        shortages = tuple(_shortages(target, capacity))
        checked.append((target, shortages))
        if shortages or not capacity.guest_shares_scratch:
            continue
        retained[target.path] = max(
            retained.get(target.path, 0), target.guest_disk_mib
        )

    ready = []
    blocked = []
    diagnostics = []
    for target, shortages in checked:
        retained_mib = retained.get(target.path, 0)
        if not shortages and retained_mib > target.guest_disk_mib:
            required = target.storage_mib + retained_mib
            shortages = tuple(
                _shared_shortages(required, capacity.storage_mib)
            )
        if not shortages:
            ready.append(target)
            continue

        blocked.append((target, shortages))
        label = str(target.path)
        if target.case:
            label += f" {target.case}"
        reasons = ", ".join(map(str, shortages))
        diagnostics.append(f"{label}  {reasons}")

    return tuple(ready), blocked, diagnostics


def preflight(targets, *, measure, stdin=None, stderr=None):
    """Check cases and retained disks before running any target."""
    stdin = sys.stdin if stdin is None else stdin
    stderr = sys.stderr if stderr is None else stderr
    targets = tuple(targets)

    while True:
        try:
            capacity = measure()
        except CapacityError as error:
            capacity = None
            diagnostics = [f"Capacity unknown. {error}"]
            allow_skip = False
        else:
            diagnostics = list(map(str, _report_shortages(capacity)))
            allow_skip = not diagnostics
            ready, blocked, issues = _check_targets(targets, capacity)
            diagnostics.extend(issues)

        if not diagnostics:
            return Preflight(capacity, targets)

        interactive = (
            stdin is not None and stdin.isatty()
            and stderr is not None and stderr.isatty()
        )
        if not interactive:
            diagnostics.append(
                "Stopped non-interactive run. Resolve the shortages "
                "or rerun in a terminal."
            )
        print(*diagnostics, sep="\n", file=stderr)

        if interactive:
            choice = _choice(stdin, stderr, allow_skip=allow_skip)
            if choice == "recheck":
                continue
            if choice == "skip":
                skipped = tuple(
                    Skipped(target, reasons)
                    for target, reasons in blocked
                )
                return Preflight(
                    capacity, ready, skipped,
                    diagnostics=tuple(diagnostics),
                )

        return Preflight(
            capacity, stopped=True, diagnostics=tuple(diagnostics)
        )


def admission(target, capacity, running=(), *, current=None):
    """Use an idle snapshot and whole process tree peak requests."""
    if any(_report_shortages(capacity)) or any(
        _shortages(target, capacity)
    ):
        return "NO_FIT"

    # Live readings already reflect any resources in use. Charge
    # reservations against the idle budget only, even before a
    # worker has reached its peak.
    running = tuple(running)
    if running and any(_shortages(target, capacity, running)):
        return "WAIT"

    if current is None:
        return "FIT"

    # A changed mount can put separate reservations on one disk.
    # Wait for the next idle snapshot before combining them.
    if running and (
        capacity.guest_shares_scratch != current.guest_shares_scratch
    ):
        return "WAIT"
    if any(_report_shortages(current)) or any(
        _shortages(target, current)
    ):
        return "WAIT" if running else "NO_FIT"
    return "FIT"
