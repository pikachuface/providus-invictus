from __future__ import annotations

import os
import secrets
import signal
import subprocess
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from select import select
from time import monotonic

from tools.lab.adapters.worker import MAX_DIAGNOSTIC, MAX_LINE


RUN_SECONDS = 10
CONSOLE_SECONDS = 60
CONSOLE_FAILURES = {
    "authenticated": ("console failed",),
    "identified": ("console failed",),
    "applied": (
        "console failed",
        "plan failed",
        "plan differs",
        "wrong certificate accepted",
        "apply failed",
        "changes remain",
        "traffic differs",
    ),
}
CONSOLE_GOALS = tuple(CONSOLE_FAILURES)
# Allow the worker both guest waits (terminate, then kill) and exit.
CLOSE_SECONDS = 5
REAP_SECONDS = 2
REFUSAL_EXIT_CODE = 1
REFUSALS = ("refused swap", "refused extra-link")
CANCELLATIONS = ("launcher lost", "deadline")


@dataclass
class Result:
    last: str = "starting"
    reason: str = ""
    exit_code: int | None = None
    error: str = ""
    cleanup_error: str = ""
    disposal: str = "unconfirmed"


@dataclass
class Pending:
    event: str | None = "creating"
    line: bytearray = field(default_factory=bytearray)
    is_chr_guest: bool = False
    goal: str = "ready"


def _command(fault, *, disk_fd, console, mounts):
    from tools.lab.adapters.sandbox import command

    marker = secrets.token_hex(8)
    argv = command(
        marker, fault, disk_fd=disk_fd, console=console, mounts=mounts
    )
    if not argv or argv[0] != "/usr/bin/bwrap":
        raise ValueError("Expected the lab sandbox")
    return argv


def reset_signals():
    """Only call at the start of the dedicated supervisor process."""
    for number in signal.valid_signals():
        # Popen restores SIGPIPE for the sandbox at exec.
        if number == signal.SIGPIPE:
            continue
        if signal.getsignal(number) == signal.SIG_IGN:
            signal.signal(number, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, [])


def require_chr_grant(directory, identity):
    if not isinstance(directory, Path):
        raise RuntimeError("Missing CHR disk grant")
    if not isinstance(identity, tuple) or len(identity) != 2:
        raise RuntimeError("Missing CHR disk grant identity")
    device, inode = identity
    if type(device) is not int or device < 0:
        raise RuntimeError("Invalid CHR disk grant device")
    if type(inode) is not int or inode <= 0:
        raise RuntimeError("Invalid CHR disk grant inode")


def console_failure(goal, reason):
    failure, separator, detail = reason.partition(": ")
    if failure not in CONSOLE_FAILURES.get(goal, ()):
        return False
    if not separator:
        return True
    return (
        failure == "traffic differs" and len(reason) <= MAX_LINE
        and bool(detail) and detail.isascii() and detail.isprintable()
    )


def require_goal(console):
    allowed = ("", *CONSOLE_GOALS)
    if type(console) is not str or console not in allowed:
        raise ValueError("Invalid CHR console goal")


def supervise(
    launcher: int, progress: int, fault="", *,
    chr_directory: Path | None = None,
    chr_identity: tuple[int, int] | None = None,
    console: str = "",
) -> Result:
    """Run in a dedicated process. Return evidence to its caller."""
    result = Result()
    seconds = CONSOLE_SECONDS if console else RUN_SECONDS
    deadline = monotonic() + seconds
    os.set_blocking(progress, False)
    is_chr_guest = (
        chr_directory is not None or chr_identity is not None
    )
    pending = Pending(
        is_chr_guest=is_chr_guest, goal=console or "ready"
    )
    worker = None
    launch_attempted = False

    try:
        require_goal(console)
        if console and not is_chr_guest:
            raise ValueError("Missing CHR disk grant")
        if is_chr_guest and fault:
            raise ValueError("Unexpected CHR wiring fault")
        with ExitStack() as pins:
            descriptor = None
            descriptors = ()
            if is_chr_guest:
                require_chr_grant(chr_directory, chr_identity)
                from tools.lab.adapters.chr_image import open_disk

                disk = pins.enter_context(
                    open_disk(chr_directory, chr_identity)
                )
                descriptor = disk.fileno()
                descriptors = (descriptor,)

            mounts = ()
            if console == "applied":
                from tools.lab.adapters import sandbox

                mounts = sandbox.open_plan_mounts(
                    pins, chr_directory, chr_identity
                )
                descriptors += tuple(fd for _, fd, _ in mounts)

            command = _command(
                fault, disk_fd=descriptor, console=console,
                mounts=mounts,
            )
            launch_attempted = True
            worker = _launch(command, descriptors)

        result.reason = _monitor(
            worker, launcher, progress, deadline, fault, result,
            pending,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        result.error = str(error)
        if worker is None:
            result.error = f"{type(error).__name__}: {error}"
        if not launch_attempted:
            result.disposal = "not started"
    finally:
        if worker is not None:
            _dispose(worker, result, pending)
    return result


def _launch(command, descriptors):
    # The supervisor owns the Bubblewrap child. The runner and
    # launcher relay never signal that child directly.
    return subprocess.Popen(
        command,
        cwd="/",
        env={},
        close_fds=True,
        pass_fds=descriptors,
        start_new_session=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
    )


def _monitor(
    worker, launcher, progress, deadline, fault, result, pending,
):
    line = pending.line
    while True:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return "deadline"

        readers = [launcher, worker.stdout, worker.stderr]
        available, _, _ = select(readers, [], [], remaining)
        if launcher in available:
            request = os.read(launcher, MAX_LINE)
            if not request:
                return "launcher lost"
            if pending.event is not None:
                raise ValueError("Unexpected launcher request")
            if request == b"stop\n" and result.last == pending.goal:
                return "stop"
            if request == b"continue\n" and result.last == "creating":
                pending.event = "verified"
                if fault:
                    pending.event = f"refused {fault}"
            elif request == b"boot\n" and result.last == "verified":
                # The last writer may have exited with boot queued.
                readable, _, _ = select([launcher], [], [], 0)
                if readable:
                    if os.read(launcher, MAX_LINE):
                        raise ValueError("Extra launcher request")
                    return "launcher lost"
                if monotonic() >= deadline:
                    return "deadline"
                pending.event = pending.goal
            else:
                raise ValueError("Unexpected launcher request")
            worker.stdin.write(request)

        if worker.stdout not in available:
            if worker.stderr in available:
                raise ValueError("Worker diagnostic or early exit")
            continue

        # A partial line must never block the deadline or launcher.
        byte = worker.stdout.read(1)
        if not byte:
            raise ValueError("Worker stopped before completion")
        if pending.event is None:
            raise ValueError(f"Unexpected output after {result.last}")
        if monotonic() >= deadline:
            line.extend(byte)
            return "deadline"
        if byte != b"\n":
            line.extend(byte)
            if len(line) > MAX_LINE:
                raise ValueError("Worker line too long")
            continue

        event = pending.event
        reason = line.decode("ascii", "replace")
        if console_failure(event, reason):
            line.clear()
            pending.event = None
            return reason
        if line != event.encode("ascii"):
            if pending.is_chr_guest:
                raise ValueError(f"Expected worker event {event}")
            actual = line.decode("ascii")
            raise ValueError(f"Unexpected worker event {actual!r}")
        line.clear()
        result.last = event
        pending.event = None
        if event.startswith("refused "):
            return event

        try:
            os.write(progress, event.encode("ascii") + b"\n")
        except (BlockingIOError, BrokenPipeError):
            # The caller receives the final result independently.
            pass


def _dispose(worker, result, pending):
    worker.stdin.close()
    try:
        try:
            worker.wait(timeout=CLOSE_SECONDS)
        except subprocess.TimeoutExpired:
            result.cleanup_error = "Worker shutdown timeout"
            worker.kill()
            worker.wait(timeout=REAP_SECONDS)
        result.exit_code = worker.returncode

        diagnostic = _read_to_eof(worker.stderr)
        if diagnostic and pending.is_chr_guest:
            result.error = f"{result.error} CHR worker failed".strip()
        elif diagnostic:
            detail = diagnostic.decode("ascii", "replace").strip()
            result.error = f"{result.error} {detail}".strip()
        output = pending.line + _read_to_eof(worker.stdout)
        _verify_cleanup(result, output, pending)
    except subprocess.TimeoutExpired:
        # TimeoutExpired includes the command and its private marker.
        result.cleanup_error = "Worker reap timeout"
    except (OSError, ValueError) as error:
        result.cleanup_error = (
            f"{result.cleanup_error} {error}".strip()
        )
    finally:
        worker.stdout.close()
        worker.stderr.close()


def _read_to_eof(stream):
    os.set_blocking(stream.fileno(), False)
    data = stream.read(MAX_DIAGNOSTIC + 1)
    if data is None or stream.read(1) != b"":
        raise ValueError("Worker pipe still open or excessive output")
    if len(data) > MAX_DIAGNOSTIC:
        raise ValueError("Worker output too long")
    return data


def _verify_cleanup(result, output, state):
    pending = state.event
    cancelled = result.reason in CANCELLATIONS
    if cancelled and pending in REFUSALS:
        if (
            result.exit_code != REFUSAL_EXIT_CODE
            or output != f"{pending}\n".encode("ascii")
            or result.error
        ):
            raise ValueError(f"Expected {pending} and exit one")
        result.last = pending
    elif result.reason in REFUSALS:
        if result.exit_code != REFUSAL_EXIT_CODE or output:
            result.error += " Invalid refusal exit or output"
            return
    elif result.exit_code != 0:
        raise ValueError("Expected closed and exit zero")
    elif state.is_chr_guest and pending and not cancelled:
        raise ValueError(f"Missing CHR worker event {pending}")
    elif cancelled and pending:
        # CHR may see control EOF while waiting for the login prompt.
        # The same can happen during the dialogue, before the worker
        # reports either the requested goal or a refused proof.
        at_goal = state.is_chr_guest and pending == state.goal
        line, _, receipt = output.partition(b"\n")
        event = line.decode("ascii", "replace")
        accepted = event == pending or (
            at_goal and console_failure(pending, event)
        )
        bare = at_goal and output == b"closed\n"
        if not bare and not (accepted and receipt == b"closed\n"):
            raise ValueError(f"Invalid shutdown awaiting {pending}")

        # A late ready confirms shutdown but cannot prove the guest
        # was live before cancellation.
        # A late console goal or refusal also proves only shutdown.
        # Keep the last timely checkpoint and the cancellation reason.
        if pending != state.goal:
            result.last = pending
    elif output != b"closed\n":
        raise ValueError("Expected closed and exit zero")

    if not result.cleanup_error:
        result.disposal = "confirmed"
