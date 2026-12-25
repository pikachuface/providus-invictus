"""Run one scenario module with its own unittest cleanup stack."""

import atexit
import ctypes
import inspect
import json
import os
import sys
import unittest
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from select import PIPE_BUF
from time import monotonic

from discovery.manifests import Target
from discovery.paths import REPOSITORY, module_name
from discovery.scenario_cases import loaded_cases
from discovery.suites import load_suite, use_local_tests
from execution.progress import LiveResults
from results.python_results import describe_error, safe_message


def case_name(test):
    return f"{type(test).__qualname__}.{test._testMethodName}"


def guarded_case(test, name, send, grants):
    # Check before TestCase.run so refusal runs neither setUp nor
    # the test. Returning lets unittest unwind class/module fixtures.
    original = test.run

    def run(result):
        if not send("check", name) or grants.read(1) != b"C":
            result.stop()
            send("blocked", name)
            return result
        return original(result)

    return run


def guard_setup(case, path, result):
    # Capture the descriptor so super().setUpClass() still binds
    # to the subclass. Only classes from this suite are wrapped.
    original = inspect.getattr_static(case, "setUpClass")
    if original is unittest.TestCase.__dict__["setUpClass"]:
        return

    @classmethod
    def setup(cls):
        if cls is case:
            requested = result.send("setup", str(path))
            if not requested or result.grants.read(1) != b"R":
                result.stop()
                result.send("abandoned", str(path))
                raise RuntimeError("Scenario class setup refused")
        return original.__get__(None, cls)()

    case.setUpClass = setup


class CaseProgress:
    """Keep the original timings when replaying a completed case."""

    def __init__(self, send):
        self.send = send

    def start_test(self, title):
        self.title = title
        self.started = monotonic()
        self.steps = []
        self.step = None

    def start_step(self, label):
        self.step = label, monotonic()

    def finish_step(self, label, status, message=""):
        elapsed = None
        if self.step and self.step[0] == label:
            elapsed = monotonic() - self.step[1]
        self.steps.append((label, status, message, elapsed))
        self.step = None

    def finish_test(self, status, message):
        self.elapsed = monotonic() - self.started

    def issue(self, label, status, message):
        # The result itself carries errors outside a test.
        self.send("issue", label, message)


def disk_grant(line):
    if not line.endswith(b"\n"):
        raise ValueError("Incomplete disk grant")
    fields = json.loads(line.decode("ascii"))
    if not isinstance(fields, list) or len(fields) != 3:
        raise ValueError("Expected directory, device and inode")

    directory, device, inode = fields
    if not isinstance(directory, str) or "\0" in directory:
        raise ValueError("Invalid guest directory")
    path = Path(directory)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Expected an absolute guest directory")

    if type(device) is not int or device < 0:
        raise ValueError("Invalid guest device")
    if type(inode) is not int or inode <= 0:
        raise ValueError("Invalid guest inode")
    return path, (device, inode)


class LaunchPermission:
    """Ask the lease owner before each invocation."""

    def __init__(self, send, grants):
        self.send = send
        self.grants = grants

    def reserve(self, target):
        requested = self.send("request", target.case)
        code = self.grants.read(1) if requested else b""
        if code == b"+" and not target.guest_disk_mib:
            return None
        if code == b"D" and target.guest_disk_mib:
            line = self.grants.readline(PIPE_BUF - len(code))
            try:
                return disk_grant(line)
            except (ValueError, RecursionError) as error:
                message = "Scenario launch refused"
                raise RuntimeError(message) from error
        raise RuntimeError("Scenario launch refused")

    def confirm_cleanup(self, target):
        self.send("disposed", target.case)


class WorkerResults(LiveResults):
    def __init__(self, send, grants, targets):
        super().__init__(
            CaseProgress(send),
            scenarios=True,
            cases={target.case: target for target in targets},
            lease=LaunchPermission(send, grants),
        )
        self.send = send
        self.grants = grants

    def stopTest(self, test):
        super().stopTest(test)
        sent = self.send(
            "result",
            case_name(test),
            self.progress.title,
            self.progress.elapsed,
            self.progress.steps,
            asdict(self.items[-1]),
        )
        if not sent:
            self.stop()
            return

        # Stop before unittest can enter the next class fixture.
        if self.unstarted and not self.shouldStop:
            requested = self.send("next", case_name(test))
            if not requested or self.grants.read(1) != b"N":
                self.stop()
                self.send("stopped", case_name(test))


def execute(path, declared, ready, send, grants):
    use_local_tests()
    targets = tuple(
        Target(path, case, (), memory, storage, guest)
        for case, (memory, storage, guest) in declared.items()
    )
    with ExitStack() as pending:
        suite = load_suite(
            path,
            scenario_targets=targets,
            admitted_cases=set(ready),
            on_abandon=pending.callback,
        )
        os.chdir(REPOSITORY)
        # Imports can allocate fixtures. Refusal here must unwind
        # them without invoking setUpModule.
        if not send("loaded", str(path)) or grants.read(1) != b"R":
            send("abandoned", str(path))
            return

        admitted = [t for t in targets if t.case in ready]
        outcomes = WorkerResults(send, grants, admitted)
        classes = set()
        for name, test in loaded_cases(suite, module_name(path)):
            test.run = guarded_case(test, name, send, grants)
            classes.add(type(test))
        for case in classes:
            guard_setup(case, path, outcomes)
        suite.run(result=outcomes)


PR_SET_CHILD_SUBREAPER = 36


def adopt_descendants():
    # A supervisor can create a new session. Orphaned descendants
    # must still belong to this worker until it checks disposal.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
        raise OSError(ctypes.get_errno(), "Cannot adopt descendants")


def children_remain():
    # Only the dedicated worker may inspect all its own children.
    # A zero PID means a live child. A positive PID means the test
    # left an exit status uncollected. Neither proves clean disposal.
    found = False
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return found
        if not pid:
            return True
        found = True


def check_shutdown():
    # Python ignores SystemExit in exit callbacks. The parent still
    # requires a clean worker exit before releasing the reservation.
    confirmed = False
    try:
        confirmed = not children_remain()
        if not confirmed:
            os.write(2, b"Unconfirmed worker descendant at exit\n")
    finally:
        if not confirmed:
            os._exit(1)


def main():
    descriptor, path, declared, ready = sys.argv[1:]
    events = int(descriptor)
    os.set_inheritable(events, False)
    # A test reading stdin must never consume a launch decision.
    grants = os.fdopen(os.dup(0), "rb")
    with open(os.devnull, "rb") as empty:
        os.dup2(empty.fileno(), 0)

    with grants, os.fdopen(events, "wb", buffering=0) as output:
        def send(*fields):
            # A vanished owner cannot grant more work. Let unittest
            # unwind fixtures even when no one can receive a notice.
            message = json.dumps(fields).encode("ascii") + b"\n"
            try:
                return output.write(message) == len(message)
            except BrokenPipeError:
                return False

        adopt_descendants()
        # Exit callbacks run in reverse registration order.
        atexit.register(check_shutdown)
        interruption = None
        try:
            execute(
                Path(path), json.loads(declared), json.loads(ready),
                send, grants,
            )
        except KeyboardInterrupt as error:
            # The lab controller chains failed cleanup to the
            # original interrupt. Preserve both across the pipe.
            cause = error.__cause__
            if cause is not None:
                failure = type(cause), cause, cause.__traceback__
                detail = describe_error(failure, source=path)
                print(detail, file=sys.stderr)
            interruption = safe_message(error)
        except (Exception, SystemExit):
            message = describe_error(sys.exc_info(), source=path)
            send("issue", path, message)
        unresolved = children_remain()
        if unresolved:
            send("issue", path, "Worker descendant unaccounted for")
        if interruption is not None:
            send("interrupted", path, interruption)
        if unresolved:
            # Even an interrupted worker must retain its reservation.
            raise SystemExit(1)
        if interruption is None:
            send("done", path)
