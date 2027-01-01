import fcntl
import os
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.scalarstring import LiteralScalarString


@contextmanager
def locked(root):
    # The checkout directory survives both replacements. No lock file to clean up.
    directory = os.open(root, os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        yield
    finally:
        os.close(directory)


@contextmanager
def prepare(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        copy = Path(output.name)
        try:
            if isinstance(content, bytes):
                output.write(content)
            else:
                YAML().dump(content, output)
            output.flush()
            os.fsync(output.fileno())
            yield copy
        finally:
            copy.unlink(missing_ok=True)


def publish(copy, path, original):
    if original is None:
        # Atomic creation fails if another writer just created the file.
        os.link(copy, path)
        copy.unlink()
    else:
        os.replace(copy, path)


def update_entry(entries, name, fields, previous):
    if previous in entries and name != previous:
        position = list(entries).index(previous)
        entries.insert(position, name, entries.pop(previous))
        if previous in entries.ca.items:
            entries.ca.items[name] = entries.ca.items.pop(previous)
    # YAML aliases may share this description with another entry.
    entry = entries[name] = deepcopy(entries.get(name, CommentedMap()))
    for field in list(entry):
        if field not in fields:
            del entry[field]
    entry.update(fields)
    if "details" in fields:
        entry["details"] = LiteralScalarString(fields["details"])


def remove_entry(entries, name, original):
    if name not in entries:
        return
    position = list(entries).index(name)
    del entries[name]
    if position == len(entries):
        return

    # ruamel attaches comments above the next key to the preceding value.
    following = list(entries)[position]
    line, _ = entries.lc.key(following)
    comments = []
    for text in reversed(original.decode().splitlines()[:line]):
        if not text.lstrip().startswith("#"):
            if text.strip():
                break
            continue
        comments.append(text.lstrip()[1:].lstrip())
    if comments:
        entries.yaml_set_comment_before_after_key(
            following, before="\n".join(reversed(comments)), indent=2,
        )
