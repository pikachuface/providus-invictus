"""Validate retained evidence before writing or rendering it."""

from datetime import datetime

from .activity import (
    ANNOTATIONS,
    settings,
    validate_annotations,
    validate_order,
)
from .changes import contains_change, diff_fingerprint
from .usage import account
from .validation import (
    digest,
    fields,
    index,
    items,
    position,
    require,
    revision,
    text,
    validate_anchor,
)


def validate_sessions(sessions):
    for session in sessions.values():
        fields(session, "id name thread parent mapping coverage",
               "requested configured")
        for key in ("requested", "configured"):
            if key in session:
                settings(session[key], snapshot=True)
        for key in ("name", "thread", "mapping", "coverage"):
            text(session[key])
        seen = set()
        current = session["id"]
        while current is not None:
            require(current in sessions and current not in seen,
                    "Unknown parent or circular session mapping.")
            seen.add(current)
            current = sessions[current]["parent"]


def validate_observation(entry, sessions, observations):
    fields(entry, "id origin session line timestamp kind provenance "
                  "observed disclosure text focus text_sha256",
           ANNOTATIONS)
    require(entry["session"] in sessions, "Unknown session.")
    origin = entry["origin"]
    require(origin in observations and
            observations[origin]["origin"] == origin,
            "Give each group one observation as its origin.")
    text(entry["kind"])
    provenance = (
        "original",
        "mirrored",
        "reconstructed",
        "uncertain",
    )
    require(entry["provenance"] in provenance, "Unknown provenance.")

    disclosure = entry["disclosure"]
    if disclosure != "unavailable":
        position(entry["line"])
    else:
        require(entry["line"] is None, "Unexpected source line.")

    metadata = validate_annotations(entry)
    if disclosure in ("unavailable", "withheld"):
        require(entry["text"] == entry["focus"] == "" and
                entry["text_sha256"] is None and
                entry["observed"] is None and
                entry["timestamp"] is None,
                "Omit withheld or unavailable content.")
        return

    if entry["timestamp"] is not None:
        datetime.fromisoformat(text(entry["timestamp"]))
    if metadata:
        return
    require(disclosure in ("complete", "excerpt", "redacted"),
            "Unknown disclosure.")
    messages = ("user message", "assistant message")
    tools = ("exec input", "apply_patch input", "tool output")
    allowed = messages
    if disclosure != "complete":
        allowed += tools
    require(entry["observed"] in allowed,
            "Check the observed type and disclosure.")
    passage = text(entry["text"])
    require(digest(passage) == entry["text_sha256"],
            "Retained text fingerprint mismatch.")
    focus = entry["focus"]
    if focus != "":
        first = passage.find(text(focus))
        require(first >= 0 and first == passage.rfind(focus),
                "Choose a unique focus within the permitted text.")


def validate_change(change, observations):
    fields(change, "id title revision parent path side line "
                   "diff diff_sha256 links")
    validate_anchor(change)
    revision(change["parent"])
    text(change["title"])
    diff = text(change["diff"])
    require(diff_fingerprint(change) == change["diff_sha256"],
            "Retained diff fingerprint mismatch.")
    require(contains_change(diff, change["side"], change["line"]),
            "The selected change is missing from this hunk.")

    linked = set()
    require(isinstance(change["links"], list), "Expected links.")
    for link in change["links"]:
        fields(link, "observation label relationship reviewer "
                     "uncertainty")
        require(link["observation"] in observations,
                "Unknown linked observation.")
        target = observations[link["observation"]]
        require("usage" not in target and "turn" not in target,
                "Link source evidence instead of agent metadata.")
        require(link["observation"] not in linked,
                "Link an observation only once per change.")
        linked.add(link["observation"])
        require(link["relationship"] in
                ("explicit", "reviewed", "unknown"),
                "Unknown relationship.")
        for key in ("label", "reviewer", "uncertainty"):
            text(link[key])


def validate(report):
    fields(report, "title repository base head limitations sessions "
                   "observations changes")
    text(report["title"])
    text(report["repository"])
    revision(report["base"])
    revision(report["head"])
    for limitation in items(report["limitations"]):
        text(limitation)

    sessions = index(report["sessions"])
    validate_sessions(sessions)
    observations = index(report["observations"])
    for entry in observations.values():
        validate_observation(entry, sessions, observations)
    validate_order(observations)
    account(observations.values(), sessions, verify=True)
    for change in index(report["changes"]).values():
        validate_change(change, observations)
