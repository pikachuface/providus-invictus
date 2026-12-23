"""Common checks for reviewed selections and retained data."""

import json
import re
from hashlib import sha256
from pathlib import PurePosixPath


class Invalid(ValueError):
    """Only fixed labels and numeric positions reach diagnostics."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def unique_keys(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "Duplicate JSON key.")
    return result


def reject_constant(_value):
    # Python otherwise accepts NaN and infinity outside JSON strings.
    raise ValueError


def read_json(raw):
    try:
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_keys,
            parse_constant=reject_constant,
        )
    except (ValueError, RecursionError):
        raise Invalid("Expected valid UTF-8 JSON with unique keys.")


def fields(item, names, optional=""):
    expected = set(names.split())
    expected.update(key for key in optional.split() if key in item)
    require(isinstance(item, dict) and set(item) == expected,
            "Check the required fields. Extra fields are forbidden.")


def text(value):
    require(isinstance(value, str) and value.strip(),
            "Expected non-empty text.")
    value.encode("utf-8")
    return value


def items(values):
    require(isinstance(values, list) and values,
            "Expected a non-empty list.")
    return values


def index(values):
    result = {}
    for value in items(values):
        key = text(value["id"])
        require(key not in result, "Duplicate ID.")
        result[key] = value
    return result


def position(line):
    require(type(line) is int and line > 0,
            "Expected a positive line number.")


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def revision(value):
    require(re.fullmatch("[0-9a-f]{40}", text(value)),
            "Use full lowercase Git commit IDs.")


def repository_path(value):
    path = text(value)
    parts = PurePosixPath(path)
    require(not parts.is_absolute() and ".." not in parts.parts
            and parts.parts and str(parts) == path
            and path.isprintable(), "Use a repository-relative path.")


def validate_anchor(change):
    revision(change["revision"])
    repository_path(change["path"])
    require(change["side"] in ("new", "old"), "Choose new or old.")
    position(change["line"])


def check_metadata(item, thread):
    for metadata in (item, item.get("metadata")):
        if metadata is None:
            continue
        require(isinstance(metadata, dict), "Invalid metadata.")
        require(metadata.get("thread_id", thread) == thread,
                "Selected thread identity conflicts with mapping.")
        for flag in ("is_meta", "hidden", "is_hidden", "is_internal"):
            require(metadata.get(flag, False) is False,
                    "Hidden or ambiguous evidence.")
        for flag in ("visible", "is_visible"):
            require(metadata.get(flag, True) is True,
                    "Hidden or ambiguous evidence.")
        require(metadata.get("visibility", "visible") == "visible",
                "Unsupported visibility.")
        channels = (None, "final", "commentary")
        require(metadata.get("channel") in channels,
                "Unsupported message channel.")
