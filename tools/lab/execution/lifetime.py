"""Keep the runner alive to verify its two direct children."""

import json
import subprocess
from threading import Lock
from time import monotonic

from .supervisor import (
    CANCELLATIONS,
    CLOSE_SECONDS,
    CONSOLE_FAILURE,
    CONSOLE_SECONDS,
    REAP_SECONDS,
    REFUSALS,
    REFUSAL_EXIT_CODE,
    RUN_SECONDS,
    Result,
    require_goal,
)


START_SECONDS = 3
OVERHEAD_SECONDS = START_SECONDS + CLOSE_SECONDS + REAP_SECONDS
TOTAL_SECONDS = RUN_SECONDS + OVERHEAD_SECONDS
_guard = Lock()


def require_available():
    if _guard.locked():
        raise RuntimeError("Previous lab disposal unconfirmed")


def run(start_relay, start_supervisor, drive, *, console=""):
    """Only the launcher relay sends requests to the supervisor."""
    require_goal(console)
    if not _guard.acquire(blocking=False):
        raise RuntimeError("Previous lab disposal unconfirmed")

    seconds = TOTAL_SECONDS
    if console:
        seconds = CONSOLE_SECONDS + OVERHEAD_SECONDS
    deadline = monotonic() + seconds
    relay = start_relay()
    supervisor = None
    try:
        supervisor = start_supervisor(relay.stdout)
        relay.stdout.close()
        drive(relay, supervisor, deadline)
    except BaseException as original:
        try:
            _finish(relay, supervisor, deadline, console)
        except Exception as cleanup:
            _raise_with_cleanup(original, cleanup)
        raise
    return _finish(relay, supervisor, deadline, console)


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


def _finish(relay, supervisor, deadline, console):
    try:
        close_launcher(relay)
    except BaseException as original:
        # Even a failed relay reap must leave time for disposal.
        if supervisor is None:
            raise
        try:
            _completion(supervisor, deadline, console)
        except Exception as cleanup:
            _raise_with_cleanup(original, cleanup)
        raise

    if supervisor is None:
        raise RuntimeError("Supervisor startup unconfirmed")
    result = _completion(supervisor, deadline, console)
    _guard.release()
    if result.error:
        if console:
            raise RuntimeError(
                f"CHR console failed. last={result.last}, "
                f"reason={result.reason}, disposal={result.disposal}"
            )
        raise RuntimeError(str(result))
    return result


def _completion(supervisor, deadline, console):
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
        if console:
            raise RuntimeError("CHR console supervisor failed")
        raise RuntimeError(f"Supervisor failed: {evidence!r}")
    return read_result(evidence, console=console)


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise RuntimeError("Duplicate supervisor result field")
    return fields


def read_result(evidence, *, console=""):
    require_goal(console)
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
    if result.cleanup_error:
        if console:
            raise RuntimeError("CHR console disposal unconfirmed")
        raise RuntimeError(str(result))
    if result.disposal == "not started":
        if (
            result.last == "starting"
            and not result.reason
            and result.exit_code is None
            and result.error
        ):
            return result
    confirmed = result.disposal == "confirmed"
    if confirmed and _consistent_exit(result, console):
        return result

    if console:
        raise RuntimeError("CHR console disposal unconfirmed")
    raise RuntimeError(f"Disposal unconfirmed: {result}")


def _consistent_exit(result, console):
    if type(result.exit_code) is not int:
        return False
    cancelled = result.reason in CANCELLATIONS
    if not console and result.last in REFUSALS:
        return (
            result.exit_code == REFUSAL_EXIT_CODE
            and (cancelled or result.reason == result.last)
        )
    if result.exit_code != 0:
        return False
    if console and result.error:
        return (
            result.last == "verified"
            and result.error == CONSOLE_FAILURE
            and (cancelled or result.reason == CONSOLE_FAILURE)
        )
    goal = console or "ready"
    if result.reason == "stop":
        return result.last == goal
    if cancelled:
        return result.last in ("creating", "verified", goal)
    return False
