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


RUN_SECONDS = 10
CONSOLE_SECONDS = 40
CONSOLE_GOALS = ("authenticated", "identified")
CONSOLE_FAILURE = "console failed"
# Allow the worker both guest waits (terminate, then kill) and exit.
CLOSE_SECONDS = 5
REAP_SECONDS = 2
MAX_LINE = 64
MAX_DIAGNOSTIC = 1024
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
    chr_boot: bool = False
    goal: str = "ready"


def _command(fault, *, disk_fd=None, console=""):
    from tools.lab.adapters.sandbox import command

    marker = secrets.token_hex(8)
    if console:
        argv = command(
            marker, fault, disk_fd=disk_fd, console=console
        )
    elif disk_fd is None:
        argv = command(marker, fault)
    else:
        argv = command(marker, fault, disk_fd=disk_fd)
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
    chr_boot = chr_directory is not None or chr_identity is not None
    pending = Pending(chr_boot=chr_boot, goal=console or "ready")
    worker = None
    launch_attempted = False

    try:
        require_goal(console)
        if console and not chr_boot:
            raise ValueError("Missing CHR disk grant")
        if chr_boot and fault:
            raise ValueError("Unexpected CHR wiring fault")
        with ExitStack() as disks:
            descriptors = ()
            if chr_boot:
                require_chr_grant(chr_directory, chr_identity)
                from tools.lab.adapters.chr_image import open_disk

                disk = disks.enter_context(
                    open_disk(chr_directory, chr_identity)
                )
                descriptor = disk.fileno()
                command = _command(
                    fault, disk_fd=descriptor, console=console
                )
                descriptors = (descriptor,)
            else:
                command = _command(fault)

            launch_attempted = True
            worker = _launch(command, descriptors)

        result.reason = _monitor(
            worker, launcher, progress, deadline, fault, result,
            pending,
        )
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        if console and worker is None:
            result.error = "CHR console setup failed"
        elif worker is None:
            result.error = f"{type(error).__name__}: {error}"
        else:
            result.error = str(error)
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
            # Already queued output cannot answer this request.
            if (
                pending.goal in CONSOLE_GOALS
                and worker.stdout in available
            ):
                raise ValueError("Unexpected output before request")
            if request == b"stop\n" and result.last == pending.goal:
                if (
                    pending.goal in CONSOLE_GOALS
                    and monotonic() >= deadline
                ):
                    return "deadline"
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
        if (
            event in CONSOLE_GOALS
            and line == CONSOLE_FAILURE.encode("ascii")
        ):
            line.clear()
            pending.event = None
            result.error = CONSOLE_FAILURE
            return CONSOLE_FAILURE
        if line != event.encode("ascii"):
            if pending.chr_boot:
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
        if diagnostic and pending.goal in CONSOLE_GOALS:
            raise ValueError("CHR worker diagnostic")
        if diagnostic and pending.chr_boot:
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
    if state.goal in CONSOLE_GOALS and result.error:
        if result.reason != CONSOLE_FAILURE:
            raise ValueError("Unexpected CHR worker failure")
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
    elif state.chr_boot and pending and not cancelled:
        raise ValueError(f"Missing CHR worker event {pending}")
    elif cancelled and pending:
        # CHR may see control EOF while waiting for the login prompt.
        expected = f"{pending}\nclosed\n".encode("ascii")
        if state.chr_boot and pending == state.goal:
            failed = f"{CONSOLE_FAILURE}\nclosed\n".encode("ascii")
            if pending in CONSOLE_GOALS and output == failed:
                result.error = CONSOLE_FAILURE
            elif output not in (b"closed\n", expected):
                raise ValueError(
                    f"Expected closed or {pending} then closed"
                )
        elif output != expected:
            raise ValueError(f"Expected {pending} then closed")
        # A late ready confirms shutdown but cannot prove the guest
        # was live before cancellation.
        if pending != state.goal:
            result.last = pending
    elif output != b"closed\n":
        raise ValueError("Expected closed and exit zero")

    if not result.cleanup_error:
        result.disposal = "confirmed"
