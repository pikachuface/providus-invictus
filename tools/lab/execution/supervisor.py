from __future__ import annotations

import os
import secrets
import signal
import subprocess
from dataclasses import dataclass
from select import select
from time import monotonic


RUN_SECONDS = 10
# Allow the worker both guest waits (terminate, then kill) and exit.
CLOSE_SECONDS = 5
REAP_SECONDS = 2
MAX_LINE = 64
MAX_DIAGNOSTIC = 1024
REFUSAL_EXIT_CODE = 1


@dataclass
class Result:
    last: str = "starting"
    reason: str = ""
    exit_code: int | None = None
    error: str = ""
    cleanup_error: str = ""


def _command(fault):
    from tools.lab.adapters.sandbox import command

    argv = command(secrets.token_hex(8), fault)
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


def supervise(launcher: int, progress: int, fault="") -> Result:
    """Run in a dedicated process. Return evidence to its caller."""
    result = Result()
    deadline = monotonic() + RUN_SECONDS
    os.set_blocking(progress, False)

    try:
        worker = subprocess.Popen(
            _command(fault),
            cwd="/",
            env={},
            close_fds=True,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
    except (ImportError, OSError, ValueError) as error:
        return Result(error=f"{type(error).__name__}: {error}")

    try:
        result.reason = _monitor(
            worker, launcher, progress, deadline, fault, result
        )
    except (OSError, ValueError) as error:
        result.error = str(error)
    finally:
        _dispose(worker, result)
    return result


def _monitor(worker, launcher, progress, deadline, fault, result):
    expected = "creating"
    line = bytearray()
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
            if request == b"stop\n" and result.last == "ready":
                return "stop"
            paused = expected is None and result.last == "creating"
            if request != b"continue\n" or not paused:
                raise ValueError("Unexpected launcher request")
            worker.stdin.write(request)
            expected = f"refused {fault}" if fault else "verified"

        if worker.stdout not in available:
            if worker.stderr in available:
                raise ValueError("Worker diagnostic or early exit")
            continue

        # A partial line must never block the deadline or launcher.
        byte = worker.stdout.read(1)
        if not byte:
            raise ValueError("Worker stopped before completion")
        if expected is None:
            raise ValueError(f"Unexpected output after {result.last}")
        if byte != b"\n":
            line.extend(byte)
            if len(line) > MAX_LINE:
                raise ValueError("Worker line too long")
            continue

        event = line.decode("ascii")
        line.clear()
        if event != expected:
            raise ValueError(f"Unexpected worker event {event!r}")
        result.last = event
        if event.startswith("refused "):
            return event
        if event == "verified":
            expected = "ready"
            continue

        expected = None
        try:
            os.write(progress, event.encode("ascii") + b"\n")
        except (BlockingIOError, BrokenPipeError):
            # The caller receives the final result independently.
            pass


def _dispose(worker, result):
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
        if diagnostic:
            detail = diagnostic.decode("ascii", "replace").strip()
            result.error = f"{result.error} {detail}".strip()
        output = _read_to_eof(worker.stdout)
        _verify_cleanup(result, output)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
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


def _verify_cleanup(result, output):
    if result.reason.startswith("refused "):
        if result.exit_code != REFUSAL_EXIT_CODE or output:
            result.error += " Invalid refusal exit or output"
        return
    if output != b"closed\n" or result.exit_code != 0:
        raise ValueError("Expected closed and exit zero")
