import fcntl
import os
from contextlib import contextmanager, suppress
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.scalarstring import LiteralScalarString


@contextmanager
def locked(root):
    # A lock on a replaced file would protect only the old copy.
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
    output = NamedTemporaryFile(dir=path.parent, delete=False)
    copy = Path(output.name)
    try:
        with output:
            if isinstance(content, bytes):
                output.write(content)
            else:
                YAML().dump(content, output)
            output.flush()
            os.fsync(output.fileno())
        yield copy
    finally:
        # A leftover temporary name cannot undo a successful replacement.
        with suppress(OSError):
            copy.unlink(missing_ok=True)


def move_into_place(copy, path, original):
    if original is None:
        # Atomic creation fails if another writer just created the file.
        os.link(copy, path)
    else:
        os.replace(copy, path)


def update_entry(entries, name, fields, previous, original):
    if previous in entries and name != previous:
        position = list(entries).index(previous)
        entries.insert(position, name, entries.pop(previous))
        # ruamel stores comments separately, indexed by the old entry name.
        if previous in entries.ca.items:
            entries.ca.items[name] = entries.ca.items.pop(previous)
    # YAML aliases may share this description with another entry.
    entry = entries[name] = deepcopy(entries.get(name, CommentedMap()))
    if entry and next(reversed(entry)) not in fields:
        keep_following_comment(entries, list(entries).index(name) + 1, original)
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
    keep_following_comment(entries, position, original)


def keep_following_comment(entries, position, original):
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
