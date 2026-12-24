"""Drive the launcher and observe its supervisor independently."""

import os
import signal
import subprocess
import sys
from contextlib import ExitStack, suppress
from functools import partial
from pathlib import Path
from select import PIPE_BUF, select
from time import monotonic

from tools.lab.execution import lifetime
from tools.lab.execution.supervisor import (
    CONSOLE_SECONDS,
    RUN_SECONDS,
    require_chr_grant,
    require_goal,
)


ROOT = Path(__file__).resolve().parents[4]

# Only this process holds the write end of the lifetime pipe.
LAUNCHER = """
import os
import sys

for line in sys.stdin.buffer:
    os.write(1, line)
"""

SUPERVISOR = """
import json
import sys
from dataclasses import asdict
from pathlib import Path

_, root, fault, console, *grant = sys.argv
sys.path.insert(0, root)
from tools.lab.execution import supervisor

supervisor.reset_signals()
if grant:
    directory, device, inode = grant
    result = supervisor.supervise(
        0, 1, fault,
        console=console,
        chr_directory=Path(directory),
        chr_identity=(int(device), int(inode)),
    )
else:
    result = supervisor.supervise(0, 1, fault, console=console)
print(json.dumps(asdict(result)), file=sys.stderr)
"""


class Child:
    def __init__(
        self, source, *args,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ):
        # -B still reads bytecode. Keep the runner's fresh cache
        # even though each child starts in / with an empty
        # environment.
        if not sys.pycache_prefix:
            raise RuntimeError("Missing test runner cache prefix")
        cache = Path(sys.pycache_prefix).absolute()
        self.process = subprocess.Popen(
            [
                "/usr/bin/python3",
                "-ISB",
                "-X", f"pycache_prefix={cache}",
                "-c", source,
                *args,
            ],
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            env={},
            cwd="/",
            start_new_session=True,
            close_fds=True,
            bufsize=0,
        )

    def close(self):
        lifetime.close_launcher(self.process)


def rehearse(
    scenario, *, fault="", interrupt="", stall=False, chr_boot=False,
    console="",
):
    scenario.require_scenarios()
    require_goal(console)
    if console and (
        chr_boot or stall or interrupt not in ("", console)
    ):
        raise ValueError("Expected a single CHR console goal")
    if (console or chr_boot) and fault:
        raise ValueError("Unexpected CHR wiring fault")
    killed_relay = None
    with ExitStack() as stack:
        reader, writer = os.pipe()
        stack.callback(os.close, reader)
        stack.callback(os.close, writer)

        def start_relay():
            return Child(LAUNCHER, stdout=subprocess.PIPE).process

        def start_supervisor(requests, *, grant=()):
            return Child(
                SUPERVISOR,
                str(ROOT),
                fault,
                console,
                *grant,
                stdin=requests,
                stdout=writer,
                stderr=subprocess.PIPE,
            ).process

        def drive(relay, supervisor, deadline):
            def remaining():
                return max(0, deadline - monotonic())

            def checkpoint(name):
                nonlocal killed_relay
                readers = [reader, supervisor.stderr]
                ready, _, _ = select(readers, [], [], remaining())
                if reader not in ready:
                    # Read the startup error from the completion pipe.
                    # The same pipe tells us if the run ended before
                    # reaching this checkpoint.
                    return False
                expected = name.encode() + b"\n"
                if os.read(reader, PIPE_BUF) != expected:
                    raise RuntimeError(f"Expected {name}")
                if interrupt == name:
                    relay.kill()
                    killed_relay = relay
                    return False
                return True

            exchange(
                checkpoint, relay.stdin, writer, fault, stall,
                console or "ready",
            )

            # Keep the relay alive while the runner waits separately.
            select([supervisor.stderr], [], [], remaining())
            if stall and relay.poll() is not None:
                raise RuntimeError("Stalled launcher relay exited")

        started = monotonic()
        result = run_guarded(
            scenario, start_relay, start_supervisor, drive,
            requires_disk=chr_boot or bool(console),
            run_seconds=CONSOLE_SECONDS if console else RUN_SECONDS,
        )
        if console:
            reason = "launcher lost" if interrupt else "stop"
            if result.last != console or result.reason != reason:
                raise RuntimeError(
                    f"Expected {console} and {reason}. "
                    f"last={result.last}, reason={result.reason}, "
                    f"disposal={result.disposal}"
                )
        if chr_boot and result.last != "ready":
            raise RuntimeError(
                "CHR readiness failed. Login prompt unconfirmed. "
                f"last={result.last}, reason={result.reason}, "
                f"disposal={result.disposal}, "
                f"exit_code={result.exit_code}"
            )
        if interrupt and (
            killed_relay is None
            or killed_relay.returncode != -signal.SIGKILL
        ):
            raise RuntimeError("Missing launcher relay kill")
        if stall and monotonic() - started < RUN_SECONDS:
            raise RuntimeError("Premature deadline")
        return result


def run_guarded(
    scenario, start_relay, start_supervisor, drive, *,
    requires_disk=False, run_seconds=RUN_SECONDS,
):
    lifetime.require_available()
    directory = scenario.before_boot()
    try:
        identity = scenario.guest_directory_identity
        if requires_disk:
            require_chr_grant(directory, identity)
            device, inode = identity
            grant = (str(directory), str(device), str(inode))
            start_supervisor = partial(start_supervisor, grant=grant)
        elif directory is not None or identity is not None:
            raise RuntimeError("Disk grant for a diskless launch")
        result = lifetime.run(
            start_relay, start_supervisor, drive,
            run_seconds=run_seconds,
        )
    except BaseException:
        # A failed check can still have confirmed disposal. Preserve
        # the original error or interruption if confirmation fails.
        with suppress(Exception):
            lifetime.require_available()
            scenario.disposed()
        raise

    lifetime.require_available()
    scenario.disposed()
    return result


def exchange(checkpoint, requests, progress, fault, stall, goal):
    if not checkpoint("creating"):
        return
    requests.write(b"continue\n")

    if fault or not checkpoint("verified"):
        return
    if stall:
        fill_pipe(progress)
    requests.write(b"boot\n")

    if not stall and checkpoint(goal):
        requests.write(b"stop\n")


def fill_pipe(writer):
    if os.get_blocking(writer):
        raise AssertionError("Supervisor progress pipe is blocking")
    try:
        # No reader drains this pipe until the supervisor exits.
        while True:
            os.write(writer, bytes(PIPE_BUF))
    except BlockingIOError:
        pass
