"""Generate one private report from a reviewed local selection."""

import json
import os
import sys
from pathlib import Path

if __package__:
    USAGE = """Usage: python3 -m tools.agents.trace
    select CASE.json EVIDENCE.json
    render EVIDENCE.json REPORT.html"""
else:
    # Find tools.agents.trace without importing from the caller.
    checkout_root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(checkout_root))
    __package__ = "tools.agents.trace"
    USAGE = """Usage: ./bin/trace select CASE.json EVIDENCE.json
       ./bin/trace render EVIDENCE.json REPORT.html

Use the full path to the launcher from outside its checkout."""

from .models.fields import Invalid, read_json
from .models.validation import validate


def write_private(path, content):
    # Never overwrite an earlier review or follow an output symlink.
    def create(name, flags):
        return os.open(name, flags, 0o600)

    with open(path, "xb", opener=create) as stream:
        stream.write(content.encode("utf-8"))


def generate(action, source):
    data = read_json(source.read_bytes())
    if action == "select":
        from .execution.selection import select

        report = select(data, source.parent)
        validate(report)
        return json.dumps(report, ensure_ascii=False, indent=2) + "\n"

    from .views.documents.page import render_report

    validate(data)
    return render_report(data)


def main(args):
    if args in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    if len(args) != 3 or args[0] not in ("select", "render"):
        print(USAGE, file=sys.stderr)
        return 2

    try:
        action, source, target = args
        result = generate(action, Path(source))
        write_private(Path(target), result)
        return 0
    except Invalid as error:
        detail = str(error)
    except FileExistsError:
        detail = "Choose a new output file."
    except OSError:
        detail = "Check file locations and permissions."
    except Exception:
        # Decoder errors and subprocess arguments can contain secrets.
        detail = "Check the input format and local dependencies."

    print(f"Trace failed. {detail}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
