"""Interpret and fingerprint the selected lines of a Git diff."""

import json
import re

from .fields import digest


HEADER = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def diff_rows(diff: str):
    """Yield the prefixed row and its old and new line numbers."""
    old = new = None
    for row in diff.removesuffix("\n").split("\n"):
        header = HEADER.match(row)
        if header:
            old, new = map(int, header.groups())
            yield row, None, None
            continue

        before = old if row.startswith((" ", "-")) else None
        after = new if row.startswith((" ", "+")) else None
        yield row, before, after
        if before is not None:
            old += 1
        if after is not None:
            new += 1


def contains_change(diff, side, line):
    for row, old, new in diff_rows(diff):
        if side == "new" and new == line and row.startswith("+"):
            return True
        if side == "old" and old == line and row.startswith("-"):
            return True
    return False


def diff_fingerprint(change):
    # JSON keeps field boundaries even when the path or diff contains
    # punctuation, quotes or line breaks.
    selection = [
        change["revision"],
        change["parent"],
        change["path"],
        change["side"],
        change["line"],
        change["diff"],
    ]
    return digest(json.dumps(selection, separators=(",", ":")))
