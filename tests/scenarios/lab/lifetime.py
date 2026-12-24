"""Drive the launcher and observe its supervisor independently."""

import json
import os
import signal
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from select import PIPE_BUF, select
from time import monotonic

from tools.lab.execution.supervisor import (
    CLOSE_SECONDS,
    REAP_SECONDS,
    RUN_SECONDS,
    Result,
)


ROOT = Path(__file__).resolve().parents[3]
START_SECONDS = 3
TOTAL_SECONDS = (
    START_SECONDS + RUN_SECONDS + CLOSE_SECONDS + REAP_SECONDS
)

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

sys.path.insert(0, sys.argv[1])
from tools.lab.execution import supervisor

supervisor.reset_signals()
if sys.argv[3] == 'inject':
    verify = supervisor._verify_cleanup

    def fail_check(result, output):
        verify(result, output)
        raise ValueError('Injected failure')

    supervisor._verify_cleanup = fail_check

result = supervisor.supervise(0, 1, sys.argv[2])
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
        self.process.kill()
        self.process.wait(timeout=REAP_SECONDS)
        for stream in (
            self.process.stdin,
            self.process.stdout,
            self.process.stderr,
        ):
            if stream:
                stream.close()


def rehearse(
    scenario, *, fault="", interrupt="", stall=False,
    inject_failure=False,
):
    scenario.require_scenarios()
    with ExitStack() as stack:
        reader, writer = os.pipe()
        stack.callback(os.close, reader)
        stack.callback(os.close, writer)
        relay = Child(LAUNCHER, stdout=subprocess.PIPE)
        stack.callback(relay.close)
        launcher = relay.process

        started = monotonic()
        monitor = Child(
            SUPERVISOR,
            str(ROOT),
            fault,
            "inject" if inject_failure else "",
            stdin=launcher.stdout,
            stdout=writer,
            stderr=subprocess.PIPE,
        )
        stack.callback(monitor.close)
        launcher.stdout.close()
        supervisor = monitor.process

        def remaining():
            return max(0, started + TOTAL_SECONDS - monotonic())

        def checkpoint(name):
            ready, _, _ = select(
                [reader, supervisor.stderr], [], [], remaining()
            )
            if reader not in ready:
                # Read the startup error from the completion pipe.
                return False
            if os.read(reader, PIPE_BUF) != name.encode() + b"\n":
                raise RuntimeError(f"Expected {name}")
            if interrupt == name:
                launcher.kill()
                launcher.wait(timeout=REAP_SECONDS)
                return False
            return True

        if checkpoint("creating"):
            if stall:
                fill_pipe(writer)
            launcher.stdin.write(b"continue\n")
            if not stall and not fault and checkpoint("ready"):
                launcher.stdin.write(b"stop\n")

        _, evidence = supervisor.communicate(timeout=remaining())
        if supervisor.returncode != 0:
            raise RuntimeError(f"Supervisor failed: {evidence!r}")
        result = read_result(evidence, inject_failure)
        if interrupt and launcher.returncode != -signal.SIGKILL:
            raise RuntimeError("Missing launcher kill evidence")
        if stall:
            if launcher.poll() is not None:
                raise RuntimeError("Stalled launcher exited early")
            if monotonic() - started < RUN_SECONDS:
                raise RuntimeError("Premature deadline")
        return result


def read_result(evidence, inject_failure):
    fields = json.loads(evidence)
    if fields.keys() != vars(Result()).keys():
        raise RuntimeError("Incomplete supervisor result")
    result = Result(**fields)
    if result.error or (result.cleanup_error and not inject_failure):
        raise RuntimeError(str(result))
    return result


def fill_pipe(writer):
    os.set_blocking(writer, False)
    try:
        # No reader drains this pipe until the supervisor exits.
        while True:
            os.write(writer, bytes(PIPE_BUF))
    except BlockingIOError:
        pass
