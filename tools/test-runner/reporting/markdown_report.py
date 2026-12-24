import os
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from discovery.inputs import check_parents
from results.result_tree import UNSUCCESSFUL, ResultItem
from reporting.terminal_tree import MAX_WIDTH, tree_lines


def widest_status(item: ResultItem) -> int:
    width = len(item.summary())
    for child in item.children:
        width = max(width, widest_status(child))
    return width


def render_markdown(root: ResultItem) -> str:
    status_width = widest_status(root)
    rows = tree_lines(root, MAX_WIDTH, status_width=status_width)
    status_column = max(len(row.text) for row in rows if row.status)
    lines = ["# Test results", "", "<pre>"]

    for row in rows:
        if not row.status:
            lines.append(escape(row.text, quote=False))
            continue

        # Align the visible text before escaping markup characters.
        heading = row.text.ljust(status_column)
        status = escape(row.status, quote=False)
        if row.status in UNSUCCESSFUL:
            status = f"<strong>{status}</strong>"
        lines.append(escape(heading, quote=False) + status)

    lines.append("</pre>")
    return "\n".join(lines) + "\n"


def write_report(root: ResultItem, destination: Path) -> None:
    report = render_markdown(root)
    check_parents(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    # Publish only after the whole report has been written.
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(staged, flags, 0o600), "wb") as stream:
            stream.write(report.encode("utf-8"))
        check_parents(destination)
        staged.replace(destination)
