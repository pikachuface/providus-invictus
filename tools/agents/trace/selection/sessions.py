"""Match reviewed passages against individual native JSONL lines."""

from collections import defaultdict
from hashlib import sha256
from mmap import ACCESS_READ, mmap

from ..evidence.activity import ANNOTATIONS
from ..evidence.fields import (
    Invalid,
    digest,
    fields,
    index,
    position,
    read_json,
    require,
    text,
)
from ..evidence.usage import account
from .git import attach_diffs, verify_convention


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


def message_parts(payload, disclosure, thread):
    phases = (None, "commentary", "final_answer")
    require(payload.get("phase") in phases,
            "Unsupported message phase.")
    roles = {"user": "input_text", "assistant": "output_text"}
    role = payload["role"]
    require(role in roles, "Unsupported message role.")
    if disclosure == "complete":
        require(len(payload["content"]) == 1,
                "Use excerpts for multi-part messages.")

    parts = []
    for part in payload["content"]:
        check_metadata(part, thread)
        if part["type"] not in roles.values():
            continue
        require(part["type"] == roles[role],
                "Text type conflicts with message role.")
        parts.append(text(part["text"]))
    return f"{role} message", parts


def permitted_fields(payload, disclosure, thread):
    if payload["type"] == "message":
        return message_parts(payload, disclosure, thread)

    require("role" not in payload, "Unexpected tool message role.")
    require(disclosure in ("excerpt", "redacted"),
            "Tool evidence requires an excerpt.")
    if payload["type"] == "custom_tool_call":
        name = payload["name"]
        require(name in ("apply_patch", "exec"),
                "Unsupported edit tool.")
        return f"{name} input", [text(payload["input"])]
    if payload["type"] == "function_call_output":
        return "tool output", [text(payload["output"])]
    raise Invalid("Unsupported evidence type.")


def retained(entry, observed=None, timestamp=None, **metadata):
    names = (
        "id origin session line kind provenance disclosure "
        "text focus timestamp"
    )
    if entry["disclosure"] != "unavailable":
        names += " record_sha256"
    fields({"timestamp": None, **entry}, names, ANNOTATIONS)
    if observed is None:
        require("turn" not in entry and "usage" not in entry,
                "Omit unavailable metadata.")
        require(entry.get("timestamp") is None,
                "Omit timestamps for withheld or unavailable data.")
    passage = entry["text"]
    result = {
        "id": entry["id"],
        "origin": entry["origin"],
        "session": entry["session"],
        "line": entry["line"],
        "timestamp": timestamp,
        "kind": entry["kind"],
        "observed": observed,
        "provenance": entry["provenance"],
        "disclosure": entry["disclosure"],
        "text": passage,
        "focus": entry["focus"],
        "text_sha256": digest(passage) if passage else None,
    }
    for key in ("instruction", "convention", "order", "check"):
        if key in entry:
            result[key] = entry[key]
    result.update(metadata)
    if "convention" in result:
        verify_convention(result)
    return result


def synthetic(item):
    for data in (item, item.get("metadata") or {}):
        for flag in ("synthetic", "is_synthetic"):
            if data.get(flag, False) is not False:
                return True
    return False


def selected_usage(selection, record, thread):
    fields(selection, "previous basis")
    payload = record["payload"]
    require(record["type"] == "event_msg" and
            payload["type"] == "token_count",
            "Expected a native token count.")
    info = payload.get("info") or {}
    total = info.get("total_token_usage") or {}
    last = info.get("last_token_usage") or {}
    for item in (info, total, last):
        check_metadata(item, thread)

    levels = (record, payload, info, total, last)
    measured = not any(synthetic(item) for item in levels)
    return {
        "previous": selection["previous"],
        "basis": selection["basis"],
        "total": total.get("total_tokens") if measured else None,
        "last": last.get("total_tokens") if measured else None,
    }


def native_metadata(entry, record, timestamp, thread):
    payload = record["payload"]
    if "turn" in entry:
        require(entry["turn"] is True and "usage" not in entry and
                record["type"] == "turn_context",
                "Expected a native turn context.")
        turn = {
            "model": payload.get("model"),
            "effort": payload.get("effort"),
        }
        return retained(entry, "turn context", timestamp, turn=turn)

    usage = selected_usage(entry["usage"], record, thread)
    return retained(entry, "token count", timestamp, usage=usage)


def match(entry, raw, thread):
    line = entry["line"]
    try:
        require(entry["record_sha256"] == sha256(raw).hexdigest(),
                "Record fingerprint mismatch.")
        disclosure = entry["disclosure"]
        if disclosure == "withheld":
            return retained(entry)

        record = read_json(raw)
        payload = record["payload"]
        check_metadata(record, thread)
        check_metadata(payload, thread)
        timestamp = record.get("timestamp")
        require(entry.get("timestamp", timestamp) == timestamp,
                "Timestamp mismatch.")
        if "turn" in entry or "usage" in entry:
            return native_metadata(entry, record, timestamp, thread)

        require(record["type"] == "response_item",
                "Expected a response item.")
        observed, parts = permitted_fields(
            payload, disclosure, thread
        )
        passage = text(entry["text"])
        if payload["type"] == "custom_tool_call":
            require(passage != payload["input"],
                    "Select only the relevant part of the edit.")
        require(any(passage in part for part in parts),
                "Passage not found in a permitted field.")
        if disclosure == "complete":
            require(parts == [passage],
                    "Use an excerpt for partial messages.")

        return retained(entry, observed, timestamp)
    except Invalid as error:
        raise Invalid(f"JSONL line {line}. {error}")
    except (KeyError, TypeError):
        raise Invalid(f"JSONL line {line}. Check record fields.")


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


def extract(sessions, directory, entries):
    sources = {}
    threads = {}
    for key, session in sessions.items():
        source = session.get("source")
        if source is None:
            continue
        path = (directory / text(source)).resolve()
        thread = text(session["thread"])
        require(threads.setdefault(path, thread) == thread,
                "One source cannot identify different threads.")
        sources[key] = path

    selected = {}
    pending = defaultdict(dict)
    for entry in entries:
        if entry["disclosure"] == "unavailable":
            selected[entry["id"]] = retained(entry)
            continue

        line = entry["line"]
        position(line)
        source = sources[entry["session"]]
        group = pending[source].setdefault(line, [])
        require(not group or group[0]["origin"] == entry["origin"],
                "One source record cannot have multiple origins.")
        group.append(entry)

    for path, lines in pending.items():
        for number, raw in selected_lines(path, lines):
            for entry in lines[number]:
                result = match(entry, raw, threads[path])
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
