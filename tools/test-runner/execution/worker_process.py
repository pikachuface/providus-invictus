"""Keep worker output separate from the private control pipes."""

import json
import math
import os
import shutil
import subprocess
import sys
from collections import Counter
from select import PIPE_BUF
from time import monotonic

from discovery.manifests import unique_keys
from discovery.paths import module_name
from results.python_results import test_subject
from results.result_tree import OUTCOMES, UNSUCCESSFUL, ResultItem

# A stalled worker must not hold the scheduler indefinitely.
SILENCE_SECONDS = 300
READ_BYTES = 65536
EXIT_SECONDS = 5

START = """\
import os
import sys
import tempfile
from pathlib import Path
# Never let tempfile fall back to another disk if scratch fills up.
tempfile.tempdir = os.environ["TMPDIR"]
root = Path.cwd()
sys.path[:0] = [str(root / 'tools/test-runner'), str(root)]
from execution.worker import main
main()
"""


def read_item(fields):
    label = fields["label"]
    status = fields["status"]
    messages = fields["messages"]
    children = fields["children"]
    if (
        set(fields) != {"label", "status", "messages", "children"}
        or not isinstance(label, str) or not label.strip()
        or not isinstance(messages, list)
        or not all(isinstance(value, str) for value in messages)
        or not isinstance(children, list)
        or status not in ("", *OUTCOMES)
        or status in ("NO TESTS", "SKIP", "INCOMPLETE")
        or not status and not children
    ):
        raise ValueError("Malformed worker result")
    return ResultItem(
        label, status, messages, [read_item(row) for row in children]
    )


def duration(value):
    return (
        type(value) in (float, int)
        and math.isfinite(value) and value >= 0
    )


def check_steps(steps, item):
    if not isinstance(steps, list):
        raise ValueError("Expected scenario steps")
    available = Counter(
        (child.label, child.summary()) for child in item.children
    )
    for label, status, message, elapsed in steps:
        if (
            not isinstance(label, str)
            or status not in OUTCOMES
            or not isinstance(message, str)
            or elapsed is not None and not duration(elapsed)
        ):
            raise ValueError("Invalid scenario step")
        if not available[label, status]:
            raise ValueError("Step disagrees with scenario result")
        available[label, status] -= 1
    if any(available.values()):
        raise ValueError("Missing scenario step")


def has_blocked_check(item):
    if item.status == "BLOCKED":
        return True
    return any(has_blocked_check(child) for child in item.children)


class Worker:
    def __init__(self, path, declared, targets, folder):
        self.path = path
        self.declared = declared
        self.targets = targets
        self.folder = folder
        self.result = ResultItem(path.name)
        self.finished = {}
        self.module = "loading"
        self.active = None
        self.checking = None
        self.unconfirmed = None
        self.blocked_reason = "Case did not start"
        self.launch = None
        self.owns_lab = False
        self.disks = None
        self.terminal = None
        self.interruption = None
        self.suite_error = False
        self.buffer = bytearray()

    def start(self, repository):
        self.folder.mkdir(mode=0o700)
        reader, writer = os.pipe()
        self.events = os.fdopen(reader, "rb", buffering=0)
        try:
            self.process = self._launch(repository, writer)
        except BaseException:
            self.events.close()
            raise
        finally:
            os.close(writer)
        self.deadline = monotonic() + SILENCE_SECONDS

    def _launch(self, repository, writer):
        declared = {
            case: (
                target.memory_mib,
                target.storage_mib,
                target.guest_disk_mib,
            )
            for case, target in self.declared.items()
        }
        command = [
            sys.executable,
            "-IB",
            "-X", "utf8",
            "-X", f"pycache_prefix={self.folder / 'bytecode'}",
            "-c", START,
            str(writer),
            str(self.path),
            json.dumps(declared),
            json.dumps(list(self.targets)),
        ]
        scratch = str(self.folder.absolute())
        stdout = self.folder / "stdout"
        stderr = self.folder / "stderr"
        with stdout.open("wb") as out, stderr.open("wb") as err:
            return subprocess.Popen(
                command,
                cwd=repository,
                env=os.environ | {"TMPDIR": scratch},
                stdin=subprocess.PIPE,
                bufsize=0,
                stdout=out,
                stderr=err,
                pass_fds=(writer,),
                start_new_session=True,
            )

    def read(self):
        chunk = self.events.read(READ_BYTES)
        if not chunk:
            if self.buffer or not self.terminal:
                raise ValueError("Missing complete worker result")
            code = self.process.wait(timeout=EXIT_SECONDS)
            if code:
                raise ValueError(f"Worker exited with status {code}")
            # Each worker leads its own session. Signal zero only
            # checks existence. Never kill a group or scan the host.
            try:
                os.killpg(self.process.pid, 0)
            except ProcessLookupError:
                return False
            raise ValueError("Worker process group still exists")

        self.buffer.extend(chunk)
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            fields = json.loads(line, object_pairs_hook=unique_keys)
            self.accept(fields)
            self.deadline = monotonic() + SILENCE_SECONDS
        return True

    def accept(self, fields):
        if not isinstance(fields, list) or self.terminal:
            raise ValueError("Unexpected worker event")
        kind, name, *data = fields
        if not isinstance(name, str) or not name:
            raise ValueError("Expected a worker event name")
        if kind == "issue":
            message, = data
            if not isinstance(message, str):
                raise ValueError("Invalid suite error")
            self.suite_error = True
            self.result.record("ERROR", f"{name}\n{message}")
            return
        if kind in ("loaded", "setup", "abandoned"):
            if name != str(self.path) or data:
                raise ValueError("Wrong scenario module")
            if kind == "loaded" and self.module == "loading":
                self.module = "loaded"
                return
            if (
                kind == "setup" and self.module == "running"
                and not self.active and not self.checking
                and not self.unconfirmed
            ):
                self.module = "loaded"
                return
            if self.module == "loaded" and self.process.stdin.closed:
                self.module = "abandoned"
                self.suite_error = True
                return
            raise ValueError("Unexpected module state")
        if kind in ("done", "interrupted"):
            if kind == "interrupted":
                self.interruption, = data
                if not isinstance(self.interruption, str):
                    raise ValueError("Invalid interruption")
            elif data:
                raise ValueError("Unexpected completion data")
            if self.checking or self.active:
                raise ValueError("Incomplete scenario file")
            if name != str(self.path):
                raise ValueError("Incomplete or wrong scenario file")
            missing = self.targets.keys() - self.finished.keys()
            expected = not self.suite_error and not self.unconfirmed
            if missing and expected and kind == "done":
                raise ValueError("Missing scenario results")
            self.terminal = kind
            return
        if self.module != "running" or self.unconfirmed:
            raise ValueError(f"{name}: scenario unavailable")
        if kind == "next" and not self.active and not data:
            if self.checking or name not in self.finished:
                raise ValueError(f"Unexpected continuation {name}")
            self.checking = name
            return
        if kind == "check" and not self.active and not data:
            if self.checking or name not in self.targets:
                raise ValueError(f"Unexpected scenario {name}")
            if name in self.finished:
                raise ValueError(f"Repeated scenario {name}")
            self.checking = name
            return
        if kind == "blocked" and self.process.stdin.closed:
            if name != self.checking:
                raise ValueError(f"Unexpected blocked case {name}")
            self.checking = None
            self.suite_error = True
            return
        if kind == "stopped" and self.process.stdin.closed:
            if name != self.checking or name not in self.finished:
                raise ValueError(f"Unexpected stop after {name}")
            self.checking = None
            self.suite_error = True
            return
        if name != self.active or self.launch == "requested":
            raise ValueError(f"Unexpected worker event for {name}")
        if kind == "disposed":
            if self.launch != "granted" or data:
                raise ValueError(f"{name}: unexpected disposal")
            self.launch = None
            return
        if kind == "result":
            self.finish_case(name, data)
            self.active = None
        if self.launch == "granted":
            raise ValueError(f"{name}: disposal unconfirmed")
        if kind == "request" and not data:
            if not self.process.stdin.closed:
                self.launch = "requested"
            return
        if kind != "result":
            raise ValueError(f"Invalid event for {name}")

    def finish_case(self, name, data):
        title, elapsed, steps, fields = data
        if not isinstance(title, str) or not duration(elapsed):
            raise ValueError(f"Invalid result for {name}")
        item = read_item(fields)
        # A docstring replaces the case label with the display
        # title. The title still belongs to this scenario module.
        subject = test_subject(module_name(self.path))
        prefix = f"{subject} - "
        if (
            item.label not in (name, title)
            or not title.startswith(prefix)
            or not title.removeprefix(prefix).strip()
        ):
            raise ValueError(f"Wrong result label for {name}")
        check_steps(steps, item)
        if item.summary() not in UNSUCCESSFUL:
            if has_blocked_check(item):
                raise ValueError(f"Blocked check in {name}")
        if self.launch == "granted":
            # Keep the original interruption if it follows the case.
            item.record("ERROR", "Scenario disposal unconfirmed")
            self.launch = None
            self.unconfirmed = name
        self.finished[name] = title, elapsed, steps, item

    @property
    def waiting(self):
        return (
            self.module == "loaded"
            or self.checking is not None
            or self.launch == "requested"
        )

    def permit(self, code):
        # A stalled reader must never block the scheduler or get
        # only part of a path. Keep each decision one atomic write.
        pipe = self.process.stdin
        os.set_blocking(pipe.fileno(), False)
        if len(code) > PIPE_BUF or pipe.write(code) != len(code):
            raise OSError("Cannot send complete worker permission")
        self.deadline = monotonic() + SILENCE_SECONDS

    def approve_module(self):
        self.module = "running"
        self.permit(b"R")

    def approve_case(self):
        name = self.checking
        self.checking = None
        if name in self.finished:
            self.permit(b"N")
            return
        self.active = name
        self.permit(b"C")

    def grant(self, directory=None):
        code = b"+"
        if directory is not None:
            # The name may already refer to a replacement directory.
            info = os.fstat(self.disks.descriptor)
            grant = [str(directory), info.st_dev, info.st_ino]
            code = b"D" + json.dumps(grant).encode("ascii") + b"\n"
            if len(code) > PIPE_BUF:
                raise OSError(f"Guest path too long: {directory}")
        self.permit(code)
        self.owns_lab = True
        self.launch = "granted"

    def report(self, progress):
        for name in self.targets:
            if name not in self.finished:
                item = ResultItem(name, "BLOCKED")
                if name == self.active:
                    item.messages.append("No confirmed result")
                else:
                    item.messages.append(self.blocked_reason)
                self.result.children.append(item)
                continue
            title, elapsed, steps, item = self.finished[name]
            self.result.children.append(item)
            current = progress.summary.total + 1
            progress.view.test_heading(title, current, progress.total)
            for label, status, message, seconds in steps:
                progress.view.finish_step(
                    label, status, message, seconds, replay=True
                )
            status = item.summary()
            progress.summary.complete(status)
            progress.view.finish_test(
                status, "\n".join(item.messages), elapsed
            )
        if self.result.status == "ERROR":
            message = "\n".join(self.result.messages)
            progress.issue(str(self.path), "ERROR", message)

        self.replay("stdout", sys.stdout)
        self.replay("stderr", sys.stderr)

    def replay(self, name, stream):
        path = self.folder / name
        if path.exists():
            with path.open(encoding="utf-8", errors="replace") as log:
                shutil.copyfileobj(log, stream)
