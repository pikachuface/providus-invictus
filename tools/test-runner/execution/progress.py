import sys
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

    def __init__(
        self, progress: Progress, *,
        scenarios=False, cases=None, lease=None, inputs_stable=None,
    ):
        super().__init__()
        self.progress = progress
        self.scenarios_enabled = scenarios
        self.unstarted = dict(cases or {})
        self._target = None
        self._lease = lease
        self._inputs_stable = inputs_stable
        self._pending = None
        self.guest_directory_identity = None

    @property
    def cleanup_pending(self):
        return self._pending is not None

    def before_boot(self):
        """Reserve the active case before starting any lab child."""
        if not self.scenarios_enabled or self._lease is None:
            raise RuntimeError("Scenario launch not authorised")
        if self.cleanup_pending:
            raise RuntimeError("Previous cleanup unconfirmed")

        if self._target is None:
            raise RuntimeError("No active scenario target")
        if self._inputs_stable and not self._inputs_stable():
            raise RuntimeError("Scenario blocked by changed inputs")
        grant = self._lease.reserve(self._target)
        self._pending = self._target
        if grant is None:
            return None
        directory, self.guest_directory_identity = grant
        return directory

    def disposed(self):
        if not self.cleanup_pending:
            raise RuntimeError("No outstanding scenario launch")
        self._lease.confirm_cleanup(self._pending)
        self._pending = None
        self.guest_directory_identity = None

    def startTest(self, test):
        super().startTest(test)
        if self.scenarios_enabled:
            case = f"{type(test).__qualname__}.{test._testMethodName}"
            self._target = self.unstarted.pop(case, None)
        self.progress.start_test(self.active_title)

    def addSkip(self, test, reason):
        if not self.scenarios_enabled:
            return super().addSkip(test, reason)

        # An explicit scenario run requires every selected check.
        error = unittest.SkipTest(reason)
        self.addError(test, (unittest.SkipTest, error, None))

    def stopTest(self, test):
        # unittest propagates Ctrl+C without recording an outcome.
        # Reporting NO TESTS here would mask the interruption.
        failure = sys.exc_info()
        if isinstance(failure[1], KeyboardInterrupt):
            self.addError(test, failure)
        if self.cleanup_pending:
            self.stop()
            error = RuntimeError("Scenario cleanup unconfirmed")
            self.addError(test, (RuntimeError, error, None))
        self._target = None
        super().stopTest(test)
        item = self.items[-1]
        for step in item.children:
            if step.status == "BLOCKED":
                self.progress.finish_step(step.label, "BLOCKED")
        message = "\n".join(item.messages)
        self.progress.finish_test(item.summary(), message)

        # Stopping between cases preserves class and module cleanup.
        if not self.shouldStop and self._inputs_stable:
            if not self._inputs_stable():
                self.stop()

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
