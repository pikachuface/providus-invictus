import unittest
from time import monotonic

from results.python_results import PythonResults
from results.summary import RunSummary


class Progress:
    """Present live tests and the preview through the same view."""

    def __init__(self, total, view):
        self.total = total
        self.view = view
        self.summary = RunSummary()
        self.started = monotonic()
        self.step_started = None

    def start_test(self, label):
        self.test_started = monotonic()
        current = self.summary.total + 1
        self.view.start_test(label, current, self.total)

    def start_step(self, label):
        if self.step_started is not None:
            self.view.defer_step()
        self.step_started = monotonic()
        self.step_label = label
        self.view.start_step(label)

    def finish_step(self, label, status, message=""):
        elapsed = None
        if self.step_started is not None:
            if label == self.step_label:
                elapsed = monotonic() - self.step_started
            else:
                self.view.defer_step()
            self.step_started = None
        self.view.finish_step(label, status, message, elapsed)

    def finish_test(self, status, message=""):
        self.summary.complete(status)
        elapsed = monotonic() - self.test_started
        self.view.finish_test(status, message, elapsed)

    def issue(self, label, status, message):
        self.summary.issue(status)
        self.view.issue(label, status, message)

    def finish(self, report=None):
        elapsed = monotonic() - self.started
        self.view.finish(self.summary, elapsed, report)


class LiveResults(PythonResults):
    """Update progress as unittest records cases and steps."""

    def __init__(self, progress: Progress, *, scenarios=False):
        super().__init__()
        self.progress = progress
        self.scenarios_enabled = scenarios

    def startTest(self, test):
        super().startTest(test)
        self.progress.start_test(self.active_title)

    def addSkip(self, test, reason):
        if not self.scenarios_enabled:
            return super().addSkip(test, reason)

        # An explicit scenario run requires every selected check.
        error = unittest.SkipTest(reason)
        self.addError(test, (unittest.SkipTest, error, None))

    def stopTest(self, test):
        super().stopTest(test)
        item = self.items[-1]
        for step in item.children:
            if step.status == "BLOCKED":
                self.progress.finish_step(step.label, "BLOCKED")
        message = "\n".join(item.messages)
        self.progress.finish_test(item.summary(), message)

    def start_step(self, item):
        super().start_step(item)
        self.progress.start_step(item.label)

    def finish_step(self, item) -> bool:
        if not super().finish_step(item):
            return False

        messages = item.messages.copy()
        for check in item.children:
            for message in check.messages:
                messages.append(f"{check.label}\n{message}")
        self.progress.finish_step(
            item.label, item.summary(), "\n".join(messages)
        )
        return True

    def record_issue(self, label, status, message):
        super().record_issue(label, status, message)
        self.progress.issue(label, status, message)
