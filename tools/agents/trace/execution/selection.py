"""Collect reviewed records and their pinned Git evidence."""

from collections import defaultdict

from ..adapters.git import attach_diffs, verify_convention
from ..adapters.jsonl import selected_lines
from ..models.fields import Invalid, index, require, text
from ..models.sessions import (
    group_entry,
    match,
    register_thread,
    retained,
)
from ..models.usage import account


def select_record(entry, raw, thread):
    line = entry["line"]
    try:
        result = match(entry, raw, thread)
        verify_convention(result)
        return result
    except Invalid as error:
        raise Invalid(f"JSONL line {line}. {error}")
    except (KeyError, TypeError):
        raise Invalid(f"JSONL line {line}. Check record fields.")


def extract(sessions, directory, entries):
    sources = {}
    threads = {}
    for key, session in sessions.items():
        source = session.get("source")
        if source is None:
            continue
        path = (directory / text(source)).resolve()
        register_thread(threads, path, session["thread"])
        sources[key] = path

    selected = {}
    pending = defaultdict(dict)
    for entry in entries:
        if entry["disclosure"] == "unavailable":
            result = retained(entry)
            verify_convention(result)
            selected[entry["id"]] = result
            continue

        group_entry(pending, sources, entry)

    for path, lines in pending.items():
        for number, raw in selected_lines(path, lines):
            for entry in lines[number]:
                result = select_record(entry, raw, threads[path])
                selected[entry["id"]] = result
    return [selected[entry["id"]] for entry in entries]


def select(case, directory):
    require(case["reviewed"] is True,
            "Review the selected content before inclusion.")
    sessions = index(case["sessions"])
    entries = index(case["observations"])
    observations = extract(sessions, directory, entries.values())

    account(observations, sessions)

    report = case.copy()
    del report["reviewed"]
    report["observations"] = observations
    report["sessions"] = [
        {key: value for key, value in session.items()
         if key != "source"}
        for session in sessions.values()
    ]
    report["changes"] = [dict(change) for change in case["changes"]]
    attach_diffs(report)
    return report
