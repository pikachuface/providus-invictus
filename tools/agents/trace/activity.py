"""Validate reviewed annotations against selected evidence."""

from graphlib import CycleError, TopologicalSorter

from .changes import check_commit, git
from .validation import (
    Invalid,
    fields,
    repository_path,
    require,
    revision,
    text,
)


ANNOTATIONS = "instruction convention order check turn usage"


def settings(values, snapshot=False):
    if snapshot:
        fields(values, "model effort basis")
        text(values["basis"])
    else:
        fields(values, "model effort")
    for key in ("model", "effort"):
        if values[key] is not None:
            text(values[key])


def convention_passage(entry):
    source = entry["convention"]
    fields(source, "revision path passage")
    revision(source["revision"])
    repository_path(source["path"])
    passage = text(source["passage"])
    require(passage in entry["text"],
            "Convention passage missing from the selected text.")
    return passage


def verify_convention(entry):
    passage = convention_passage(entry)
    source = entry["convention"]
    check_commit(source["revision"])
    blob = f'{source["revision"]}:{source["path"]}'
    require(passage.encode() in git("cat-file", "blob", blob),
            "Convention passage missing from the pinned file.")


def validate_instruction(entry):
    label = entry["instruction"]
    allowed = {
        "sent": ("assistant message", "exec input"),
        "received": ("user message",),
        "historical brief": ("user message",),
        "source convention": ("user message", "assistant message"),
        "reconstruction": ("user message", "assistant message"),
    }
    require(label in allowed, "Unknown instruction type.")
    reconstructed = entry["provenance"] == "reconstructed"
    require(reconstructed == (label == "reconstruction"),
            "Label reconstructed instructions explicitly.")
    if entry["observed"] is None:
        return
    require(entry["observed"] in allowed[label],
            "Instruction conflicts with observed type.")
    if label == "source convention":
        require("convention" in entry, "Pin the source convention.")


def validate_check(entry):
    check = entry["check"]
    fields(check, "type revision command tests count result gaps")
    for key in ("revision", "result", "gaps"):
        text(check[key])
    for key in ("command", "tests"):
        if check[key] is not None:
            text(check[key])

    count = check["count"]
    if count is not None:
        require(type(count) is int and count >= 0,
                "Expected a non-negative execution count.")
    category = check["type"]
    if category in ("output", "rerun"):
        require(entry["observed"] == "tool output",
                "Direct execution checks require tool output.")
    else:
        messages = ("user message", "assistant message")
        require(category in ("claim", "review") and
                entry["observed"] in messages,
                "Expected a claim or review in a message.")
    if category == "review":
        require(count is None, "A static review has no test count.")


def validate_annotations(entry):
    if "instruction" in entry:
        validate_instruction(entry)
    if "convention" in entry:
        require("instruction" in entry, "Identify the instruction.")
        convention_passage(entry)
    if "check" in entry:
        validate_check(entry)

    if "turn" not in entry and "usage" not in entry:
        return False

    require("order" not in entry,
            "Omit order annotations on agent metadata.")
    require(entry["disclosure"] == "excerpt" and
            entry["text"] == entry["focus"] == "" and
            entry["text_sha256"] is None,
            "Keep only explicitly selected metadata.")
    if "turn" in entry:
        require(entry["observed"] == "turn context" and
                "usage" not in entry, "Expected turn metadata.")
        settings(entry["turn"])
    else:
        require(entry["observed"] == "token count",
                "Expected usage metadata.")
    return True


def validate_order(observations):
    # A replay position or timestamp alone establishes no precedence.
    # Check only reviewed references. Copies share the same origin.
    ordering = TopologicalSorter()
    for entry in observations.values():
        if "order" not in entry:
            continue
        order = entry["order"]
        fields(order, "after basis")
        text(order["basis"])
        earlier = order["after"]
        require(earlier in observations,
                "Unknown earlier observation.")
        ordering.add(entry["origin"], observations[earlier]["origin"])

    try:
        ordering.prepare()
    except CycleError:
        raise Invalid("Circular ordering of observations.")
