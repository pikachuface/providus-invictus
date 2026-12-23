"""Find a changed line in a pinned commit without a checkout."""

import json
import os
import re
import subprocess

from .validation import (
    Invalid,
    digest,
    require,
    revision,
    validate_anchor,
)


CONTEXT_LINES = 3
HEADER = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def git(*arguments):
    # Never fetch missing objects, consult replacement refs or invoke
    # a configured pager. Ignore the caller's Git tracing settings.
    result = subprocess.run(
        [
            "git",
            "--no-pager",
            "--no-replace-objects",
            "--literal-pathspecs",
            *arguments,
        ],
        env={
            "PATH": os.environ["PATH"],
            "LC_ALL": "C",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_TERMINAL_PROMPT": "0",
        },
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    require(result.returncode == 0,
            "Check local Git objects and revision ancestry.")
    return result.stdout


def check_commit(value):
    revision(value)
    require(git("cat-file", "-t", value) == b"commit\n",
            "Expected a commit.")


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


def selected_hunk(patch, side, line):
    for hunk in re.split(r"(?m)(?=^@@ -)", patch.decode())[1:]:
        # The function name after @@ may be outside the selection.
        header = HEADER.match(hunk)
        require(header, "Unsupported Git hunk header.")
        _, _, body = hunk.partition("\n")
        diff = header[0] + "\n" + body
        if contains_change(diff, side, line):
            return diff
    raise Invalid("Select a changed line on the chosen side.")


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


def attach_diff(change, base, head):
    validate_anchor(change)
    commit = change["revision"]
    check_commit(commit)
    require(commit != base, "Select a change after the base.")
    git("merge-base", "--is-ancestor", base, commit)
    git("merge-base", "--is-ancestor", commit, head)

    parents = git("rev-list", "--parents", "-1", commit).split()[1:]
    require(len(parents) == 1, "Select a single-parent commit.")
    parent = parents[0].decode("ascii")
    path = change["path"]
    comparison = (
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--ignore-submodules=all",
        parent,
        commit,
        "--",
        path,
    )
    names = git("diff", "--name-only", "-z", *comparison)
    require(names == path.encode() + b"\0",
            "Select one changed file at the chosen revision.")
    patch = git(
        "-c",
        "diff.suppressBlankEmpty=false",
        f"--attr-source={commit}",
        "diff",
        "--no-color",
        f"--unified={CONTEXT_LINES}",
        "--diff-algorithm=myers",
        "--inter-hunk-context=0",
        *comparison,
    )
    change["parent"] = parent
    change["diff"] = selected_hunk(
        patch, change["side"], change["line"]
    )
    change["diff_sha256"] = diff_fingerprint(change)


def attach_diffs(case):
    base = case["base"]
    head = case["head"]
    check_commit(base)
    check_commit(head)
    for number, change in enumerate(case["changes"], start=1):
        try:
            attach_diff(change, base, head)
        except Invalid as error:
            raise Invalid(f"Change {number}. {error}")
