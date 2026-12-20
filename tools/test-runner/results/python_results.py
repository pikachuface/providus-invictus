import traceback
import unittest
from contextlib import contextmanager
from pathlib import Path

from discovery.paths import REPOSITORY
from results.result_tree import ResultItem

RUNNER = Path(__file__).resolve().parents[1]

# Purpose:
#   Record each named Python subtest's outcome so the runner can
#   report it under its parent test.


def safe_message(value) -> str:
    try:
        return str(value)
    except Exception:
        return "message unavailable"


def describe_error(error, source=None) -> str:
    exception_type, exception, trace = error
    message = f"{exception_type.__name__}: {safe_message(exception)}"

    if isinstance(exception, SyntaxError):
        if not exception.filename and not source:
            return message
        path = Path(exception.filename or source)
        if path.is_relative_to(REPOSITORY):
            path = path.relative_to(REPOSITORY)
        if exception.lineno and exception.lineno > 0:
            return f"{path}:{exception.lineno}\n{message}"
        return f"{path}\n{message}"

    for frame in reversed(traceback.extract_tb(trace)):
        path = Path(frame.filename)
        if source and path.is_relative_to(RUNNER):
            continue
        if path.is_relative_to(REPOSITORY):
            location = path.relative_to(REPOSITORY)
            return f"{location}:{frame.lineno}\n{message}"
    if source:
        return f"{source}\n{message}"
    return message


def display_name(test, description) -> str:
    parts = type(test).__module__.split(".")
    if len(parts) > 2 and parts[0] == "tests":
        project = parts[1]
    else:
        project = parts[-1].removeprefix("test_")
    project = project.replace("-", " ").replace("_", " ").title()
    if not description:
        method = test.id().split(".")[-1].removeprefix("test_")
        description = method.replace("_", " ").capitalize()
    return f"{project} - {description}"


class PythonResults(unittest.TestResult):
    def __init__(self, progress=None):
        super().__init__()
        self.progress = progress
        self.items: list[ResultItem] = []
        self.active_test = None
        self.active_step = None
        self.interrupted_steps = []
        self.subtest_errors = []

    def startTest(self, test):
        super().startTest(test)
        self.active_test = test
        description = test.shortDescription()
        title = display_name(test, description)
        label = title if description else self.test_label(test)
        self.items.append(ResultItem(label=label))
        if self.progress:
            self.progress.start_test(title)

    def stopTest(self, test):
        super().stopTest(test)
        # assertRaises can consume the exception outside the step.
        for item, _ in self.interrupted_steps:
            self.finish_step(item)
        self.interrupted_steps.clear()
        self.subtest_errors.clear()
        self.active_test = None
        self.active_step = None
        if self.progress:
            item = self.items[-1]
            for step in item.children:
                if step.status == "BLOCKED":
                    self.progress.finish_step(step.label, "BLOCKED")
            message = "\n".join(item.messages)
            self.progress.finish_test(item.summary(), message)

    def plan_step(self, label):
        # A step declared ahead of time can be blocked by an error.
        item = ResultItem(label=label, status="BLOCKED")
        self.items[-1].children.append(item)
        return self.run_step(item)

    @contextmanager
    def run_step(self, item):
        if self.active_step:
            raise RuntimeError("Run one step at a time")
        self.active_step = item
        item.status = ""
        if self.progress:
            self.progress.start_step(item.label)
        try:
            yield
        except BaseException as error:
            # Some unittest versions report all subtests at the end.
            self.interrupted_steps.append((item, error))
            raise
        finally:
            self.active_step = None

        self.finish_step(item)

    def remember_subtest(self, error):
        if self.active_step:
            self.subtest_errors.append((self.active_step, error))

    @staticmethod
    def take_step(pending, error, status):
        for index, (item, cause) in enumerate(pending):
            skipped = status == "SKIP" and isinstance(
                cause, unittest.SkipTest
            )
            if cause is error or skipped:
                pending.pop(index)
                return item
        return None

    def finish_step(self, item):
        if any(step is item for step, _ in self.subtest_errors):
            return
        if not item.status and not item.children:
            item.status = "PASS"
        if not self.progress:
            return

        messages = item.messages.copy()
        for check in item.children:
            for message in check.messages:
                messages.append(f"{check.label}\n{message}")
        self.progress.finish_step(
            item.label, item.summary(), "\n".join(messages)
        )

    def test_label(self, test):
        module = type(test).__module__
        return test.id().removeprefix(module + ".")

    def subtest_label(self, test):
        label = test.id().removeprefix(self.active_test.id())
        return label.strip() or "Subtest"

    def record(self, test, status, message="", error=None):
        if self.active_test is None:
            # A class setup error can arrive before any test starts.
            item = ResultItem(label=test.id())
            item.record(status, message)
            self.items.append(item)
            if self.progress:
                self.progress.issue(item.label, status, message)
            return

        item = self.take_step(self.interrupted_steps, error, status)
        if item:
            if test is self.active_test:
                self.items[-1].record(status)
            else:
                message = f"{self.subtest_label(test)}\n{message}"
            item.record(status, message)
            self.finish_step(item)
            return

        if test is self.active_test:
            self.items[-1].record(status, message)
            return

        item = ResultItem(label=self.subtest_label(test))
        item.record(status, message)
        step = self.take_step(self.subtest_errors, error, status)
        parent = step or self.active_step or self.items[-1]
        parent.children.append(item)
        if step and step is not self.active_step:
            self.finish_step(step)
        elif self.progress and not self.active_step:
            self.progress.finish_step(item.label, status, message)

    def addSuccess(self, test):
        for step in self.items[-1].children:
            if step.status == "BLOCKED":
                failure = AssertionError(f"Unrun step: {step.label}")
                self.addFailure(test, (AssertionError, failure, None))
                return
        super().addSuccess(test)
        if not self.items[-1].children:
            self.record(test, "PASS")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.record(test, "FAIL", describe_error(err), err[1])

    def addError(self, test, err):
        super().addError(test, err)
        self.record(test, "ERROR", describe_error(err), err[1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        # unittest delivers a skipped subtest through addSkip.
        self.record(test, "SKIP", safe_message(reason))

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.record(
            test, "EXPECTED FAILURE", describe_error(err), err[1]
        )

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.record(test, "UNEXPECTED SUCCESS")

    def addSubTest(self, test, subtest, err):
        # Preserve unittest's own failure tracking and exit status.
        super().addSubTest(test, subtest, err)
        if err is None:
            self.record(subtest, "PASS")
            return

        exception_type, exception, trace = err
        failure = issubclass(exception_type, test.failureException)
        status = "FAIL" if failure else "ERROR"
        self.record(subtest, status, describe_error(err), exception)
