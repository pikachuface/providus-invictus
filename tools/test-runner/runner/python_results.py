import traceback
import unittest
from pathlib import Path

from . import REPOSITORY
from .result_tree import UNSUCCESSFUL, ResultItem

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
        if source and path.is_relative_to(Path(__file__).parent):
            continue
        if path.is_relative_to(REPOSITORY):
            location = path.relative_to(REPOSITORY)
            return f"{location}:{frame.lineno}\n{message}"
    if source:
        return f"{source}\n{message}"
    return message


class PythonResults(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.items: list[ResultItem] = []
        self.active_test = None

    def startTest(self, test):
        super().startTest(test)
        self.active_test = test
        self.items.append(ResultItem(label=self.test_label(test)))

    def stopTest(self, test):
        super().stopTest(test)
        self.active_test = None

    def test_label(self, test):
        module = type(test).__module__
        return test.id().removeprefix(module + ".")

    def record(self, test, status, message=""):
        if self.active_test is None:
            # A class setup error can arrive before any test starts.
            item = ResultItem(label=test.id())
            self.items.append(item)
        elif test is self.active_test:
            item = self.items[-1]
        else:
            label = test.id().removeprefix(self.active_test.id())
            item = ResultItem(label=label.strip() or "Subtest")
            self.items[-1].children.append(item)

        if status == "ERROR" or item.status not in UNSUCCESSFUL:
            item.status = status
        if message:
            item.messages.append(message)

    def addSuccess(self, test):
        super().addSuccess(test)
        if not self.items[-1].children:
            self.record(test, "PASS")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.record(test, "FAIL", describe_error(err))

    def addError(self, test, err):
        super().addError(test, err)
        self.record(test, "ERROR", describe_error(err))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        # unittest delivers a skipped subtest through addSkip.
        self.record(test, "SKIP", safe_message(reason))

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self.record(test, "EXPECTED FAILURE", describe_error(err))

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
        self.record(subtest, status, describe_error(err))
