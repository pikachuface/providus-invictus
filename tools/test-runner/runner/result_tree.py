from dataclasses import dataclass, field
from pathlib import Path

from . import TESTS

# Purpose:
#   Keep each failure with its test and show its outcome on every
#   parent directory in both reports.

UNSUCCESSFUL = (
    "ERROR",
    "FAIL",
    "UNEXPECTED SUCCESS",
)


@dataclass
class ResultItem:
    label: str
    status: str = ""
    messages: list[str] = field(default_factory=list)
    children: list["ResultItem"] = field(default_factory=list)

    def summary(self) -> str:
        if not self.children:
            return self.status or "NO TESTS"

        statuses = {child.summary() for child in self.children}
        if self.status:
            statuses.add(self.status)

        for failure in UNSUCCESSFUL:
            if failure in statuses:
                return failure

        statuses.discard("NO TESTS")
        if not statuses:
            return "NO TESTS"
        if len(statuses) == 1:
            return statuses.pop()
        return "PASS"


def build_tree(files: dict[Path, ResultItem]) -> ResultItem:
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
