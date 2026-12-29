"""Schedule independent scenario files under one owner's lease."""

import signal
import subprocess
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from selectors import DefaultSelector, EVENT_READ
from tempfile import TemporaryDirectory
from time import monotonic

from discovery.paths import REPOSITORY, SCENARIOS
from execution.capacity import CapacityError, admission, peak
from execution.guest_storage import GuestStorage
from execution.worker_process import EXIT_SECONDS, Worker

# Bound the number of open pipes even for tiny peak requests.
MAX_WORKERS = 4
# Allow an in-flight lab invocation to finish its disposal deadline.
DRAIN_SECONDS = 25
# Closing grants cannot cancel a console run. Wait longer than
# the lab's console limit plus its startup and cleanup overhead.
DISK_DRAIN_SECONDS = 80


def groups(targets, ready, directory, guest_root, run_id):
    declared = defaultdict(dict)
    for target in targets:
        path = target.path
        if (
            not path.is_relative_to(SCENARIOS) or ".." in path.parts
            or not target.case or target.case in declared[path]
        ):
            label = f"{path} {target.case}"
            raise ValueError(f"Invalid scenario: {label}")
        declared[path][target.case] = target

    selected = set(ready)
    if len(selected) != len(ready) or not selected.issubset(targets):
        raise ValueError("Expected distinct planned scenarios")

    for index, (path, cases) in enumerate(declared.items()):
        admitted = {
            name: target for name, target in cases.items()
            if target in selected
        }
        if not admitted:
            continue
        folder = Path(directory) / str(index)
        worker = Worker(path, cases, admitted, folder)
        # Shared fixtures run once. Cases in a file never overlap.
        worker.peak = peak(admitted.values())
        if worker.peak.guest_disk_mib:
            if guest_root is None or not run_id:
                raise ValueError("Missing guest storage or run ID")
            worker.disks = GuestStorage(guest_root, run_id)
        yield worker


@contextmanager
def defer_interrupt():
    """Record ownership before a pending Ctrl+C takes effect."""
    interrupted = False

    def remember(number, frame):
        nonlocal interrupted
        interrupted = True

    previous = signal.signal(signal.SIGINT, remember)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)
    if interrupted and callable(previous):
        previous(signal.SIGINT, None)


@defer_interrupt()
def start(worker, waiting, running, lease, events):
    reserved = []
    try:
        for target in worker.targets.values():
            lease.reserve(target)
            reserved.append(target)
        worker.start(REPOSITORY)
    except Exception:
        # No worker started. No invocation could be outstanding.
        for target in reserved:
            lease.confirm_cleanup(target)
        raise
    running.append(worker)
    waiting.remove(worker)
    events.register(worker.events, EVENT_READ, worker)


def require_stable(stable):
    if not stable():
        raise RuntimeError("Scenario blocked by changed inputs")


def dispatch(waiting, running, idle, measure, lease, events, stable):
    if not waiting or len(running) >= MAX_WORKERS:
        return idle, False

    current = measure()
    if any(worker.owns_lab for worker in running):
        return idle, False
    if not running:
        idle = current
    peaks = [worker.peak for worker in running]
    for worker in waiting:
        fit = admission(worker.peak, idle, peaks, current=current)
        if fit != "FIT":
            continue
        require_stable(stable)
        start(worker, waiting, running, lease, events)
        return idle, True

    if not running:
        raise RuntimeError(dispatch_problem(waiting[0].peak, idle))
    return idle, False


def dispatch_problem(request, idle):
    details = (
        f"{request.path} needs {request.memory_mib} MiB RAM. "
        f"Available {idle.memory_mib} MiB RAM. "
    )
    if idle.guest_shares_scratch and idle.guest_disk_mib > 0:
        details += (
            "Shared scratch and guest disk space "
            f"required {request.shared_storage_mib} MiB, "
            f"available {idle.storage_mib} MiB. "
        )
    else:
        details += (
            f"Scratch required {request.storage_mib} MiB, "
            f"available {idle.storage_mib} MiB. "
        )
        if request.guest_disk_mib:
            details += (
                f"Guest disk required {request.guest_disk_mib} MiB,"
                f" available {idle.guest_disk_mib} MiB. "
            )
    return details + "Check report space too."


def grant_launch(running, idle, measure, stable):
    # Keep the lab exclusive until disposal, results and exit all
    # agree. The owner can request a fresh launch after disposal.
    owners = [worker for worker in running if worker.owns_lab]
    for worker in owners or running:
        if worker.launch != "requested":
            continue
        target = worker.targets[worker.active]
        others = [w.peak for w in running if w is not worker]
        fit = admission(target, idle, others, current=measure())
        if fit == "FIT":
            require_stable(stable)
            directory = None
            if target.guest_disk_mib:
                # Honour cancellation during setup before granting.
                with defer_interrupt():
                    directory = worker.disks.prepare()
            with defer_interrupt():
                worker.grant(directory)
            return
    if running and all(worker.waiting for worker in running):
        raise RuntimeError("Insufficient capacity for lab launch")


@defer_interrupt()
def release_worker(worker, lease, events, running):
    # Draining on Ctrl+C must never repeat completed disk cleanup.
    has_disks = worker.disks and worker.disks.created
    if has_disks and worker.unconfirmed:
        raise RuntimeError("Scenario disposal unconfirmed")
    if has_disks:
        worker.disks.cleanup()
    for case, target in worker.targets.items():
        if case != worker.unconfirmed:
            lease.confirm_cleanup(target)
    if worker.unconfirmed:
        raise RuntimeError("Scenario disposal unconfirmed")

    events.unregister(worker.events)
    worker.events.close()
    worker.process.stdin.close()
    running.remove(worker)


def collect(events, running, lease, timeout, *, draining=False):
    for key, _ in events.select(timeout):
        worker = key.data
        try:
            if worker.read():
                if worker.terminal == "interrupted" and not draining:
                    raise KeyboardInterrupt(worker.interruption)
                continue
            release_worker(worker, lease, events, running)
        except Exception as error:
            events.unregister(worker.events)
            if not draining:
                detail = f"{worker.path}: {error}"
                raise RuntimeError(detail) from error
            worker.result.record("ERROR", str(error))


def schedule(waiting, running, measure, lease, events, stable, view):
    idle = None
    while waiting or running:
        collect(events, running, lease, 0)
        for worker in running:
            if not worker.waiting and monotonic() >= worker.deadline:
                raise TimeoutError(f"{worker.path}: worker stalled")

        if any(worker.unconfirmed for worker in running):
            collect(events, running, lease, EXIT_SECONDS)
            continue

        busy = any(worker.owns_lab for worker in running)
        for worker in running:
            if busy and not worker.owns_lab:
                continue
            if worker.module == "loaded":
                require_stable(stable)
                worker.approve_module()
            elif worker.checking:
                require_stable(stable)
                worker.approve_case()
                # A continuation after a result starts no new case.
                if worker.active:
                    view.scenario_started(worker.path, worker.active)

        grant_launch(running, idle, measure, stable)
        idle, started = dispatch(
            waiting, running, idle, measure, lease, events, stable
        )
        if not started and running:
            # A worker awaiting us cannot make progress on its own.
            deadline = min(
                w.deadline for w in running if not w.waiting
            )
            collect(events, running, lease, deadline - monotonic())


def drain_seconds(running):
    for worker in running:
        if worker.launch != "granted":
            continue
        target = worker.targets[worker.active]
        if target.guest_disk_mib:
            return DISK_DRAIN_SECONDS
    return DRAIN_SECONDS


@defer_interrupt()
def stop(running, waiting, reason, lease, events):
    deadline = monotonic() + drain_seconds(running)
    unresolved = any(worker.unconfirmed for worker in running)
    for worker in waiting + running:
        if unresolved and not worker.unconfirmed:
            worker.blocked_reason = "Previous cleanup unconfirmed"
            if not worker.finished and not worker.active:
                worker.result.record("BLOCKED")
                continue
        worker.result.record("ERROR", reason)
    for worker in running:
        # EOF refuses even a request already in the pipe. Keep the
        # return channel open to collect confirmed disposal.
        worker.process.stdin.close()
        if worker.launch == "requested":
            worker.launch = None

    while events.get_map() and monotonic() < deadline:
        collect(
            events, running, lease, deadline - monotonic(),
            draining=True,
        )

    for worker in running:
        worker.events.close()
        try:
            remaining = max(0, deadline - monotonic())
            worker.process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            worker.process.kill()
            worker.process.wait(timeout=EXIT_SECONDS)
        message = "Worker cleanup unconfirmed"
        if worker.disks and worker.disks.created:
            message += f". Check guest disks at {worker.disks.path}"
        worker.result.record("ERROR", message)


def run(
    targets, *, ready, scratch, lease, measure, stable, progress,
    guest_root=None, run_id=None,
):
    """Run only preflight-ready scenarios. The caller owns skips."""
    with TemporaryDirectory(dir=scratch) as directory:
        workers = list(groups(
            targets, ready, directory, guest_root, run_id
        ))
        waiting = workers.copy()
        running = []
        results = {worker.path: worker.result for worker in workers}
        with DefaultSelector() as events:
            try:
                schedule(
                    waiting, running, measure, lease, events, stable,
                    progress.view,
                )
            except KeyboardInterrupt as error:
                stop(running, waiting, "Interrupted", lease, events)
                error.results = results
                raise
            except (CapacityError, OSError, RuntimeError) as error:
                reason = f"Scenario run stopped. {error}"
                stop(running, waiting, reason, lease, events)
            except BaseException:
                stop(running, waiting, "Aborted", lease, events)
                raise
            finally:
                for worker in running:
                    if worker.disks:
                        worker.disks.close()
                for worker in workers:
                    worker.report(progress)
        return results
