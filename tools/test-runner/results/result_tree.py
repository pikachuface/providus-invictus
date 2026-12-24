from dataclasses import dataclass, field
from pathlib import Path

from discovery.paths import TESTS

# Purpose:
#   Keep each failure with its test and show its outcome on every
#   parent directory in both reports.

UNSUCCESSFUL = (
    "INCOMPLETE",
    "ERROR",
    "FAIL",
    "UNEXPECTED SUCCESS",
)
OUTCOMES = (
    "PASS",
    "SKIP",
    "BLOCKED",
    "EXPECTED FAILURE",
    "NO TESTS",
    *UNSUCCESSFUL,
)


@dataclass
class ResultItem:
    label: str
    status: str = ""
    messages: list[str] = field(default_factory=list)
    children: list["ResultItem"] = field(default_factory=list)

    def record(self, status: str, message: str = "") -> None:
        # A cleanup skip must never replace a failed assertion.
        if status == "ERROR" or self.status not in UNSUCCESSFUL:
            self.status = status
        if message:
            self.messages.append(message)

    def summary(self) -> str:
        if self.status and self.status not in OUTCOMES:
            raise ValueError(f"{self.label}: unknown {self.status!r}")
        if not self.children:
            return self.status or "NO TESTS"

        statuses = {child.summary() for child in self.children}
        if self.status:
            statuses.add(self.status)

        for failure in UNSUCCESSFUL:
            if failure in statuses:
                return failure
        if self.status:
            return self.status

        if "BLOCKED" in statuses and "SKIP" in statuses:
            return "SKIP"
        statuses.discard("NO TESTS")
        if not statuses:
            return "NO TESTS"
        if len(statuses) == 1:
            return statuses.pop()
        return "PASS"


def build_tree(files: dict[Path, ResultItem]) -> ResultItem:
    if TESTS in files:
        return files[TESTS]

    root = ResultItem(label=TESTS.name + "/")
    folders = {TESTS: root}

    for path, result in sorted(files.items()):
        parent = root
        directory = TESTS
        for name in path.parent.relative_to(TESTS).parts:
            directory = directory / name
            if directory not in folders:
                folder = ResultItem(label=name + "/")
                parent.children.append(folder)
                folders[directory] = folder
            parent = folders[directory]

        parent.children.append(result)

    return root
