"""Read Trace inputs and publish private UTF-8 files."""

import json
import os

from ..models.fields import read_json


def read_input(path):
    return read_json(path.read_bytes())


def write_evidence(path, report):
    content = json.dumps(report, ensure_ascii=False, indent=2)
    write_private(path, content + "\n")


def write_private(path, content):
    # Never overwrite an earlier review or follow an output symlink.
    def create(name, flags):
        return os.open(name, flags, 0o600)

    with open(path, "xb", opener=create) as stream:
        stream.write(content.encode("utf-8"))
