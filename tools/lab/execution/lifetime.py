"""Keep the runner alive to verify its two direct children."""

import json
import subprocess
from threading import Lock
from time import monotonic

from .supervisor import (
    CANCELLATIONS,
    CLOSE_SECONDS,
    CONSOLE_FAILURES,
    CONSOLE_GOALS,
    REAP_SECONDS,
    REFUSALS,
    REFUSAL_EXIT_CODE,
    RUN_SECONDS,
    Result,
)


START_SECONDS = 3
OVERHEAD_SECONDS = START_SECONDS + CLOSE_SECONDS + REAP_SECONDS
_guard = Lock()


def require_available():
    if _guard.locked():
        raise RuntimeError("Previous lab disposal unconfirmed")


def run(
    start_relay, start_supervisor, drive, *, run_seconds=RUN_SECONDS
):
    """Only the launcher relay sends requests to the supervisor."""
    if not _guard.acquire(blocking=False):
        raise RuntimeError("Previous lab disposal unconfirmed")

    deadline = monotonic() + run_seconds + OVERHEAD_SECONDS
    relay = start_relay()
    supervisor = None
    try:
        supervisor = start_supervisor(relay.stdout)
        relay.stdout.close()
        drive(relay, supervisor, deadline)
    except BaseException as original:
        try:
            _finish(relay, supervisor, deadline)
        except Exception as cleanup:
            _raise_with_cleanup(original, cleanup)
        raise
    return _finish(relay, supervisor, deadline)


def _raise_with_cleanup(original, cleanup):
    if not isinstance(original, Exception):
        raise original from cleanup
    # The runner reports only the outer exception message.
    raise RuntimeError(
        f"{original}\nLab shutdown failed. {cleanup}"
    ) from original


def close_launcher(process):
    """EOF first. Escalate only if the owned child fails to exit."""
    process.stdin.close()
    if process.stdout:
        process.stdout.close()
    try:
        process.wait(timeout=REAP_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=REAP_SECONDS)


def _finish(relay, supervisor, deadline):
    try:
        close_launcher(relay)
    except BaseException as original:
        # Even a failed relay reap must leave time for disposal.
        if supervisor is None:
            raise
        try:
            _completion(supervisor, deadline)
        except Exception as cleanup:
            _raise_with_cleanup(original, cleanup)
        raise

    if supervisor is None:
        raise RuntimeError("Supervisor startup unconfirmed")
    result = _completion(supervisor, deadline)
    _guard.release()
    if result.error:
        raise RuntimeError(str(result))
    return result


def _completion(supervisor, deadline):
    remaining = max(0, deadline - monotonic())
    try:
        _, evidence = supervisor.communicate(timeout=remaining)
    except subprocess.TimeoutExpired as error:
        supervisor.kill()
        supervisor.wait(timeout=REAP_SECONDS)
        message = "Supervisor timeout, disposal unconfirmed"
        raise RuntimeError(message) from error
    finally:
        supervisor.stderr.close()

    if supervisor.returncode != 0:
        raise RuntimeError(f"Supervisor failed: {evidence!r}")
    return read_result(evidence)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise RuntimeError("Duplicate supervisor result field")
    return fields


def read_result(evidence):
    try:
        fields = json.loads(
            evidence, object_pairs_hook=_unique_fields
        )
    except ValueError as error:
        raise RuntimeError("Missing or malformed evidence") from error
    expected = vars(Result()).keys()
    if not isinstance(fields, dict) or fields.keys() != expected:
        raise RuntimeError("Incomplete supervisor result")
    for key, value in fields.items():
        if key != "exit_code" and not isinstance(value, str):
            raise RuntimeError(f"Malformed supervisor field {key}")

    result = Result(**fields)
    if _consistent_disposal(result):
        return result

    # Contradictory evidence cannot confirm disposal.
    result.disposal = "unconfirmed"
    if result.cleanup_error:
        raise RuntimeError(str(result))
    raise RuntimeError(f"Disposal unconfirmed: {result}")


def _consistent_disposal(result):
    if result.cleanup_error:
        return False
    if result.disposal == "not started":
        return (
            result.last == "starting"
            and not result.reason
            and result.exit_code is None
            and bool(result.error)
        )
    return result.disposal == "confirmed" and _consistent_exit(result)


def _consistent_exit(result):
    if type(result.exit_code) is not int:
        return False
    cancelled = result.reason in CANCELLATIONS
    if result.last in REFUSALS:
        return (
            result.exit_code == REFUSAL_EXIT_CODE
            and (cancelled or result.reason == result.last)
        )
    if result.exit_code != 0:
        return False
    # Results omit the goal. Check the reasons for every console goal.
    for reasons in CONSOLE_FAILURES.values():
        if result.reason in reasons:
            return result.last == "verified"
    goals = ("ready", *CONSOLE_GOALS)
    if result.reason == "stop":
        return result.last in goals
    if cancelled:
        return result.last in ("creating", "verified", *goals)
    return False
