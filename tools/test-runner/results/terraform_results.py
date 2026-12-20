import json
from pathlib import Path

from results.result_tree import ResultItem

# Purpose:
#   Read simulated OpenTofu events without invoking OpenTofu.
#   Keep run diagnostics beneath the file that produced them.


def read_report(output: str, expected_files: list[Path]):
    files = {}
    for path in expected_files:
        files[path] = ResultItem(label=path.name)

    runs = {}
    diagnostics = []
    for line in output.splitlines():
        event = json.loads(line)
        kind = event["type"]
        if kind == "diagnostic":
            diagnostics.append(event)
            continue
        if kind not in ("test_file", "test_run"):
            continue

        result = event[kind]
        path = Path(result["path"])
        status = result["status"]
        if path not in files:
            raise ValueError(f"Unexpected OpenTofu result for {path}")
        if status not in ("pass", "skip", "fail", "error"):
            raise ValueError(f"{path}: unknown status {status!r}")

        if kind == "test_file":
            files[path].status = status.upper()
        else:
            name = result["run"]
            run = ResultItem(label=name, status=status.upper())
            files[path].children.append(run)
            runs[path, name] = run

    for path, file in files.items():
        if not file.status:
            file.status = "ERROR"
            file.messages.append("Missing OpenTofu test result")

    for event in diagnostics:
        diagnostic = event["diagnostic"]
        path = Path(event.get("@testfile", ""))
        owner = runs.get((path, event.get("@testrun")))
        if owner is None:
            owner = files.get(path)
        if owner is None:
            raise ValueError(diagnostic["summary"])

        owner.messages.append(diagnostic["summary"])
        if diagnostic.get("detail"):
            owner.messages.append(diagnostic["detail"])
        if diagnostic["severity"] != "error":
            continue
        if owner.status in ("PASS", "SKIP"):
            owner.status = "ERROR"

    return files
