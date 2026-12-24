from __future__ import annotations

import sys
from dataclasses import dataclass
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


def _shortages(target, capacity):
    if target.memory_mib > capacity.memory_mib:
        yield Shortage("RAM", target.memory_mib, capacity.memory_mib)
    if target.storage_mib > capacity.storage_mib:
        yield Shortage(
            "STORAGE", target.storage_mib, capacity.storage_mib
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
    ready = []
    blocked = []
    diagnostics = []
    for target in targets:
        shortages = tuple(_shortages(target, capacity))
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
    """Check individual peaks before running any selected target."""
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
    memory = capacity.memory_mib
    storage = capacity.storage_mib
    for worker in running:
        memory -= worker.memory_mib
        storage -= worker.storage_mib

    if current is not None:
        memory = min(memory, current.memory_mib)
        storage = min(storage, current.storage_mib)
        if any(_report_shortages(current)):
            return "WAIT" if running else "NO_FIT"

    if target.memory_mib > memory or target.storage_mib > storage:
        return "WAIT" if running else "NO_FIT"
    return "FIT"
