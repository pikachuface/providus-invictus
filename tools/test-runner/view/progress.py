import os
import shutil
import sys
from collections import Counter
from time import monotonic
from unicodedata import combining, east_asian_width

from view.terminal_tree import STATUS_GAP, wrap_text

RUNNING = "[RUNNING]"
STATUS_WIDTH = len(RUNNING)
LONG_STEP_SECONDS = 1
CLEAR_LINE = "\r\033[2K"

VERDICTS = {
    "PASS": "PASSED",
    "FAIL": "FAILED",
    "ERROR": "ERROR",
    "SKIP": "SKIPPED",
    "EXPECTED FAILURE": "EXPECTED FAILURE",
    "UNEXPECTED SUCCESS": "UNEXPECTED SUCCESS",
}

RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
CYAN = "\033[36m"
RESET = "\033[0m"

COLORS = {
    "RUNNING": CYAN,
    "OK": GREEN,
    "PASS": GREEN,
    "FAIL": RED,
    "ERROR": RED,
    "UNEXPECTED SUCCESS": RED,
    "BLOCKED": YELLOW,
    "SKIP": YELLOW,
    "EXPECTED FAILURE": YELLOW,
}


def printable(text: str) -> str:
    # A filename or exception must not move the cursor.
    return "".join(
        char if char.isprintable() else ascii(char)[1:-1]
        for char in text
    )


def columns(text: str) -> int:
    return sum(
        2 if east_asian_width(char) in ("W", "F") else 1
        for char in text if not combining(char)
    )


class Progress:
    def __init__(self, title: str, total: int, stream=None):
        self.title = printable(title)
        self.total = total
        self.stream = sys.stderr if stream is None else stream
        self.interactive = (
            self.stream.isatty() and os.getenv("TERM") != "dumb"
        )
        self.color = self.interactive and "NO_COLOR" not in os.environ
        self.active_line = False

        self.started = monotonic()
        self.current = 0
        self.step_started = None
        self.outcomes = Counter()
        self.issues = Counter()

    def _width(self) -> int:
        try:
            width = os.get_terminal_size(self.stream.fileno()).columns
        except (AttributeError, OSError, ValueError):
            width = 0
        if not width:
            width = shutil.get_terminal_size().columns

        # Some terminals advance a row at the last column.
        if self.interactive:
            return max(1, width - 1)
        return width

    def _write(self, text="", end="\n"):
        if self.active_line:
            self.stream.write(CLEAR_LINE)
        self.active_line = self.interactive and not end
        print(text, file=self.stream, end=end, flush=True)

    def _lines(self, text, indent=""):
        width = self._width() - len(indent)
        for line in text.splitlines():
            for part in wrap_text(printable(line), width):
                self._write(indent + part)

    def _details(self, message, indent="  "):
        # Let the terminal wrap paths so spaces stay part of a path.
        for line in message.splitlines():
            self._write(indent + printable(line))

    def _status(self, status, text):
        if not self.color:
            return text
        return COLORS[status] + text + RESET

    def _running(self, prefix):
        space = self._width() - columns(prefix) - STATUS_WIDTH
        if space >= 0:
            marker = self._status("RUNNING", RUNNING)
            self._write(prefix + " " * space + marker, end="")

    def start_test(self, label: str):
        self.test_started = monotonic()
        self.current += 1
        if self.current > 1 or self.issues:
            self._write()

        count = f"{self.current}/{self.total}"
        gap = self._width() - columns(self.title) - len(count)
        if gap < len(STATUS_GAP):
            self._lines(self.title)
            self._write(count)
        else:
            self._write(self.title + " " * gap + count)
        self._lines(label)
        if self.interactive:
            self._running("")

    def _step_prefix(self, label):
        prefix = "  " + printable(label)
        space = self._width() - STATUS_WIDTH
        if columns(prefix) + len(STATUS_GAP) <= space:
            return prefix

        # A wrapped label must never become part of the redraw.
        self._lines(label, "  ")
        return ""

    def start_step(self, label: str):
        self.step_started = monotonic()
        self.step_prefix = self._step_prefix(label)
        if self.interactive:
            self._running(self.step_prefix)
        else:
            self._write(self.step_prefix, end="")

    def finish_step(self, label: str, status: str, message=""):
        if status == "PASS":
            status = "OK"
        elapsed = 0
        if self.step_started is None:
            self.step_prefix = self._step_prefix(label)
        else:
            elapsed = monotonic() - self.step_started

        self._completed_step(status, elapsed)
        self.step_started = None
        self._details(message, "    ")

    def _completed_step(self, status, elapsed):
        marker = self._status(status, f"[{status}]")
        column = self._width() - STATUS_WIDTH
        duration = ""
        if elapsed >= LONG_STEP_SECONDS:
            duration = f"{elapsed:.2f}s" + STATUS_GAP
            if len(duration) > column:
                marker += "\n  " + duration.rstrip()
                duration = ""

        prefix = self.step_prefix
        space = column - columns(prefix)
        if self.step_started is not None and not self.interactive:
            # The log already contains the first half of this row.
            prefix = ""

        if self.step_prefix and space < len(duration + STATUS_GAP):
            self._write(prefix)
            prefix = ""
            space = column
        self._write(prefix + duration.rjust(space) + marker)

    def finish_test(self, status: str, message=""):
        duration = f"{monotonic() - self.test_started:.2f}s"
        label = VERDICTS[status]
        verdict = self._status(status, label)
        self.outcomes[status] += 1
        if len(label + STATUS_GAP + duration) > self._width():
            self._write(verdict)
            self._write(duration)
        else:
            self._write(verdict + STATUS_GAP + duration)
        self._details(message)

    def issue(self, label: str, status: str, message: str):
        if self.current or self.issues:
            self._write()
        self.issues[status] += 1
        self._lines(label)
        self._write(self._status(status, status))
        self._details(message)

    def _summary(self):
        counts = self.outcomes
        summary = {
            "Total": sum(counts.values()),
            "Passed": counts["PASS"],
            "Failed": counts["FAIL"] + counts["UNEXPECTED SUCCESS"],
            "Errors": counts["ERROR"],
            "Skipped": counts["SKIP"],
        }
        if counts["EXPECTED FAILURE"]:
            summary["Expected failures"] = counts["EXPECTED FAILURE"]
        if self.issues["ERROR"]:
            summary["Errors outside tests"] = self.issues["ERROR"]
        if self.issues["SKIP"]:
            summary["Skips outside tests"] = self.issues["SKIP"]
        summary["Duration"] = f"{monotonic() - self.started:.2f}s"
        return summary

    def finish(self, report=None):
        summary = self._summary()
        self._write()
        self._write("TEST RESULTS")
        key_width = max(len(label) for label in summary) + len(": ")
        values = (str(value) for value in summary.values())
        column = min(key_width, self._width() - max(map(len, values)))

        for label, value in summary.items():
            key = (label + ": ").ljust(column)
            self._lines(f"{key}{value}")
        if report is not None:
            key = "Report: ".ljust(column)
            self._write(key + printable(str(report)))
