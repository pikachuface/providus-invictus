"""Read the selected physical lines of a local JSONL file."""

from mmap import ACCESS_READ, mmap

from ..models.fields import Invalid


def selected_lines(path, lines):
    # Locate delimiters without copying any intervening records.
    with path.open("rb") as stream:
        with mmap(stream.fileno(), 0, access=ACCESS_READ) as data:
            start = 0
            for number in range(1, max(lines) + 1):
                if start >= len(data):
                    raise Invalid("Missing selected JSONL line.")
                end = data.find(b"\n", start)
                if end < 0:
                    end = len(data)
                if number in lines:
                    yield number, data[start:end].removesuffix(b"\r")
                start = end + 1
