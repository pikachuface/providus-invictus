"""Show command usage and safe diagnostics."""

import sys


MODULE_USAGE = """Usage: python3 -m tools.agents.trace
    select CASE.json EVIDENCE.json
    render EVIDENCE.json REPORT.html"""

LAUNCHER_USAGE = """Usage: ./bin/trace select CASE.json EVIDENCE.json
       ./bin/trace render EVIDENCE.json REPORT.html

Use the full path to the launcher from outside its checkout."""

OUTPUT_EXISTS = "Choose a new output file."
FILE_ERROR    = "Check file locations and permissions."
INPUT_ERROR   = "Check the input format and local dependencies."


def show_usage(*, module_mode, error=False):
    usage = MODULE_USAGE if module_mode else LAUNCHER_USAGE
    stream = sys.stderr if error else sys.stdout
    print(usage, file=stream)


def show_failure(detail):
    print(f"Trace failed. {detail}", file=sys.stderr)
