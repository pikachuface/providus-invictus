import json
import os
import subprocess
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


EXAMPLE = Path(__file__).with_name("report.json")
ROOT = Path(__file__).resolve().parents[6]
MODULE = "tools.agents.trace"
EXCLUDED = "excluded-synthetic-marker"


def message(text):
    record = {
        "timestamp": "2026-01-02T10:00:00Z",
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": text}],
        },
        "extra": EXCLUDED,
    }
    return json.dumps(record).encode()


class Trial(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.case = self.directory / "case.json"
        self.output = self.directory / "evidence.json"
        self.source = self.directory / EXCLUDED
        self.environment = {
            "PATH": os.environ["PATH"],
            "HOME": temporary.name,
            "PYTHONPATH": str(ROOT),
            "GIT_CONFIG_NOSYSTEM": "1",
        }

        # Unreferenced objects leave the index and branches alone.
        self.git("init", "--quiet", "--object-format=sha1")
        original = b"def count(order):\n    return 1\n"
        self.base = self.snapshot(original)
        code = b"def count(order):\n    return len(order.parcels)\n"
        self.head = self.snapshot(code, self.base)

        self.report = json.loads(EXAMPLE.read_bytes())
        self.report.update(base=self.base, head=self.head)
        self.change = self.report["changes"][0]
        self.change.update(revision=self.head, parent=self.base)
        self.data = deepcopy(self.report)
        self.data["reviewed"] = True
        lead, review = self.data["sessions"]
        lead["source"] = "lead.jsonl"
        review["source"] = self.source.name
        self.selected = self.data["changes"][0]
        del self.selected["diff"], self.selected["parent"]
        del self.selected["diff_sha256"]

        self.entries = self.data["observations"]
        self.lead = self.directory / lead["source"]
        for source in (self.lead, self.source):
            source.write_bytes((EXCLUDED.encode() + b"\n") * 8)
        for entry in self.entries:
            del entry["text_sha256"], entry["observed"]
            text = entry["text"]
            if entry["disclosure"] == "excerpt":
                text += EXCLUDED
            record = json.loads(message(text))
            record["timestamp"] = entry["timestamp"]
            self.replace_record(entry, json.dumps(record).encode())

    def git(self, *args, data=b""):
        return subprocess.check_output(
            ["git", *args],
            cwd=self.directory,
            env=self.environment,
            input=data,
        ).decode().strip()

    def snapshot(self, code, parent=None, tests=None):
        blob = self.git("hash-object", "-w", "--stdin", data=code)
        row = f"100644 blob {blob}\tshipping.py\n"
        if tests is not None:
            blob = self.git(
                "hash-object", "-w", "--stdin", data=tests
            )
            row += f"100644 blob {blob}\ttest_shipping.py\n"
        tree = self.git("mktree", data=row.encode())
        author = "Example <example@example.invalid> 1000000000 +0000"
        headers = f"tree {tree}\n"
        if parent:
            headers += f"parent {parent}\n"
        headers += f"author {author}\ncommitter {author}\n\nExample\n"
        return self.git(
            "hash-object", "-t", "commit", "-w", "--stdin",
            data=headers.encode(),
        )

    def run_trace(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", MODULE, *args],
            cwd=self.directory,
            env=self.environment,
            capture_output=True,
            text=True,
        )

    def select(self):
        self.case.write_text(json.dumps(self.data))
        return self.run_trace("select", self.case, self.output)

    def rejected(self):
        result = self.select()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Trace failed", result.stderr)
        self.assertNotIn(EXCLUDED, result.stdout + result.stderr)
        self.assertNotIn(str(self.directory), result.stderr)
        self.assertFalse(self.output.exists())

    def replace_record(self, entry, raw):
        source = self.source
        if entry["session"] == "lead":
            source = self.lead
        lines = source.read_bytes().splitlines()
        lines[entry["line"] - 1] = raw
        source.write_bytes(b"\n".join(lines) + b"\n")
        entry["record_sha256"] = sha256(raw).hexdigest()

    def accepted(self):
        result = self.select()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(EXCLUDED, self.output.read_text())
        return json.loads(self.output.read_bytes())
