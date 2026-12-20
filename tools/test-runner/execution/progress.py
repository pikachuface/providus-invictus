from time import monotonic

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
