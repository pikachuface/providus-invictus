"""Dispatch one Trace request and return its shell status."""

from pathlib import Path

from .models.fields import Invalid
from .views.feedback import messages


def main(args, operations, *, module_mode):
    if args in (["--help"], ["-h"]):
        messages.show_usage(module_mode=module_mode)
        return 0
    if len(args) != 3 or args[0] not in operations:
        messages.show_usage(module_mode=module_mode, error=True)
        return 2

    try:
        action, source, target = args
        operation = operations[action]
        operation(Path(source), Path(target))
        return 0
    except Invalid as error:
        detail = str(error)
    except FileExistsError:
        detail = messages.OUTPUT_EXISTS
    except OSError:
        detail = messages.FILE_ERROR
    except Exception:
        # Decoder errors and subprocess arguments can contain secrets.
        detail = messages.INPUT_ERROR

    messages.show_failure(detail)
    return 1
