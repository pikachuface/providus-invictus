"""Attribute only reviewed last samples within an original thread."""

from collections import defaultdict

from .fields import fields, require, text


def interval(entry, previous, highest, ambiguous):
    usage = entry["usage"]
    total = usage["total"]
    last = usage["last"]
    if entry["id"] != entry["origin"]:
        return None, "Copy of another observation"
    if entry["provenance"] != "original":
        return None, "Not an original measurement"
    if ambiguous:
        return None, "Multiple session aliases for this thread"
    if not total or not last or last > total:
        return None, "Missing, synthetic or incompatible measurement"
    if total <= highest:
        return None, "Reset or repeated total"
    if usage["previous"] is None:
        return None, "No reviewed interval"
    if (previous is None or previous["id"] != usage["previous"]
            or previous["session"] != entry["session"]
            or previous["line"] >= entry["line"]):
        return None, "No adjacent baseline in this thread"

    baseline = previous["usage"]
    if (baseline["total"] != highest or not baseline["last"]
            or baseline["last"] > highest):
        return None, "Missing or incompatible baseline"
    if total - highest != last:
        return None, "Interval does not match the last sample"
    return last, "Matched interval"


def account(observations, sessions, *, verify=False):
    samples = {
        item["id"]: item for item in observations if "usage" in item
    }
    # Line numbers from different files cannot order one thread.
    aliases = defaultdict(set)
    for entry in samples.values():
        if entry["provenance"] != "original":
            continue
        if entry["id"] == entry["origin"]:
            session = entry["session"]
            aliases[sessions[session]["thread"]].add(session)

    previous = {}
    highest = {}
    ordered = sorted(samples.values(), key=lambda item: item["line"])
    for entry in ordered:
        usage = entry["usage"]
        names = "previous basis total last"
        if verify:
            names += " counted reason"
        fields(usage, names)
        text(usage["basis"])
        reference = usage["previous"]
        if reference is not None:
            require(reference in samples,
                    "Unknown usage reference.")
            baseline = samples[reference]
            if baseline["session"] == entry["session"]:
                require(baseline["line"] < entry["line"],
                        "A baseline must precede its sample.")
        for key in ("total", "last", "counted"):
            value = usage.get(key)
            if value is not None:
                require(type(value) is int and value >= 0,
                        "Expected a non-negative token count.")

        thread = sessions[entry["session"]]["thread"]
        maximum = highest.get(thread, 0)
        baseline = previous.get(thread)
        ambiguous = len(aliases[thread]) > 1
        counted, reason = interval(
            entry, baseline, maximum, ambiguous
        )
        if verify:
            require(usage["counted"] == counted and
                    usage["reason"] == reason,
                    "Retained measurement does not match interval.")
        else:
            usage.update(counted=counted, reason=reason)

        # A copy cannot supply a new baseline. A missing measurement
        # breaks continuity even when the totals later look plausible.
        if entry["id"] != entry["origin"]:
            continue
        if entry["provenance"] == "original":
            previous[thread] = entry
            highest[thread] = max(maximum, usage["total"] or 0)
