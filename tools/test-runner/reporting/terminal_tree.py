import sys
from shutil import get_terminal_size
from dataclasses import dataclass
from textwrap import wrap

from results.result_tree import ResultItem

# Both reports keep each explanation directly below its test.
MAX_WIDTH = 70
STATUS_GAP = "  "


@dataclass
class TreeLine:
    text: str
    status: str = ""


def wrap_text(text: str, width: int) -> list[str]:
    # A filesystem error may contain bytes outside UTF-8.
    text = text.encode("utf-8", "backslashreplace").decode("utf-8")

    # Keep quoted parameter values intact.
    if "'" in text or '"' in text:
        return [text]

    # Preserve whitespace in quoted values and diffs.
    if not text or text[0].isspace():
        return [text]

    return wrap(
        text,
        width=max(1, width),
        break_long_words=False,
        break_on_hyphens=False,
    )


def tree_lines(
    root: ResultItem,
    width: int,
    status_width: int = 0,
) -> list[TreeLine]:
    lines = []
    width = min(width, MAX_WIDTH)

    def draw(item: ResultItem, prefix: str, continuation: str):
        status = item.summary()
        reserved = max(status_width, len(status))
        available = width - len(prefix) - len(STATUS_GAP) - reserved
        first, *remaining = wrap_text(item.label, available)
        lines.append(TreeLine(prefix + first + STATUS_GAP, status))
        for line in remaining:
            lines.append(TreeLine(continuation + line))

        detail_prefix = continuation + "  "
        available = width - len(detail_prefix)
        for message in item.messages:
            for line in message.splitlines():
                for part in wrap_text(line, available):
                    lines.append(TreeLine(detail_prefix + part))

        for index, child in enumerate(item.children):
            last = index == len(item.children) - 1
            branch = "└── " if last else "├── "
            indent = "    " if last else "│   "
            draw(child, continuation + branch, continuation + indent)

    draw(root, "", "")
    return lines


def render_tree(root: ResultItem, width: int) -> str:
    lines = tree_lines(root, width)
    return "\n".join(line.text + line.status for line in lines)


def show_tree(root: ResultItem, force=False) -> None:
    # The interactive display already showed each completed test.
    if force or not sys.stdout.isatty():
        width = get_terminal_size().columns
        print(render_tree(root, width=width))
