"""Run one observation with the tool's dependencies and an isolated checkout."""

import asyncio
import inspect
import json
import os
import secrets
import shutil
import subprocess
import sys
import unittest
from functools import lru_cache, wraps
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[5]
TOOL = ROOT / "tools/secret-manager"
ENVIRONMENT = ROOT / ".cache/secret-manager"


@lru_cache
def tool_python():
    subprocess.run(
        ["uv", "sync", "--quiet", "--locked", "--no-python-downloads", "--project", TOOL],
        env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(ENVIRONMENT)}, check=True,
    )
    return ENVIRONMENT / "bin/python"


def observes(expected):
    def decorate(test):
        @wraps(test)
        def run(self):
            with TemporaryDirectory() as directory:
                trial = subprocess.run(
                    [tool_python(), "-IB", __file__, self.id()],
                    env={"PATH": os.environ["PATH"]}, cwd=directory, text=True, capture_output=True, timeout=40,
                )
                self.assertEqual(trial.returncode, 0, trial.stderr)
                self.assertEqual(json.loads(trial.stdout), expected)

        return run
    return decorate


class Trial(unittest.TestCase):
    def prepare(self):
        self.root = Path.cwd()
        self.home = self.root / "home"
        self.home.mkdir()
        (self.root / "temp").mkdir()
        self.key = self.home / "age.key"
        os.environ.update(
            HOME=str(self.home), TMPDIR=str(self.root / "temp"), SOPS_AGE_KEY_FILE=str(self.key),
            UV_CACHE_DIR=str(self.home / "cache"), UV_OFFLINE="1", TERM="xterm-256color",
        )
        self.secret = secrets.token_hex(12)
        self.other = secrets.token_hex(12)
        recipient = self.make_key(self.key)
        (self.root / ".sops.yaml").write_text(
            "creation_rules:\n  - path_regex: ^secrets/.*\\.enc\\.yaml$\n    age: " + recipient + "\n"
        )
        self.files = self.root / "secrets/infrastructure"
        self.template = self.files / "network/.templates/wifi.yaml"
        self.template.parent.mkdir(parents=True)
        self.encrypted = self.files / "network/wifi.enc.yaml"
        self.launcher = self.root / "bin/secrets"
        self.launcher.parent.mkdir()
        shutil.copy(ROOT / "bin/secrets", self.launcher)
        shutil.copytree(TOOL, self.root / "tools/secret-manager", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".cache").mkdir()
        (self.root / ".cache/secret-manager").symlink_to(ENVIRONMENT)

    def make_key(self, path):
        subprocess.run(["age-keygen", "-o", path], check=True, capture_output=True)
        return subprocess.check_output(["age-keygen", "-y", path], text=True).strip()

    def describe(self, *names):
        entries = {name: {"description": name + " description"} for name in names}
        self.template.write_text(json.dumps({"secrets": entries}))

    def encrypt(self, values):
        self.encrypt_document(json.dumps(values), "json")

    def encrypt_document(self, document, input_type):
        data = subprocess.run(
            ["sops", "encrypt", "--input-type", input_type, "--output-type", "yaml",
             "--filename-override", self.encrypted.relative_to(self.root)],
            input=document.encode(), check=True, capture_output=True,
        )
        self.encrypted.write_bytes(data.stdout)

    def prepare_file_switch(self):
        self.template = self.template.with_name("dev.yaml")
        self.encrypted = self.encrypted.with_name("dev.enc.yaml")
        self.describe("PASSWORD", "KEEP")
        self.encrypt({"PASSWORD": self.secret, "KEEP": "dev"})
        dev = self.encrypted

        self.template = self.template.with_name("prod.yaml")
        self.encrypted = self.encrypted.with_name("prod.enc.yaml")
        self.describe("PASSWORD", "KEEP")
        self.encrypt({"PASSWORD": self.other, "KEEP": "prod"})
        return dev

    def decrypt(self, path=None):
        return json.loads(subprocess.check_output(
            ["sops", "decrypt", "--output-type", "json", path or self.encrypted]
        ))

    def check_privacy(self, *additional):
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                if any(value.encode() in data for value in (self.secret, self.other, *additional)):
                    self.fail(f"Value saved in {path.relative_to(self.root)}")


if __name__ == "__main__":
    sys.path[:0] = [str(TOOL), str(ROOT)]
    module, case, method = sys.argv[1].rsplit(".", 2)
    trial = getattr(import_module(module), case)(method)
    trial.prepare()
    observation = getattr(trial, method).__wrapped__(trial)
    if inspect.isawaitable(observation):
        observation = asyncio.run(observation)
    trial.check_privacy()
    print(json.dumps(observation))
