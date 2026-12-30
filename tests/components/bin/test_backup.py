import json
import shutil
import subprocess
import unittest
from os import getenv
from pathlib import Path
from random import randbytes
from tempfile import TemporaryDirectory

SNAPSHOTS = "restic snapshots --json"


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.state = self.home / ".local/state"
        self.data = self.state / "unifi/db"
        self.data.parent.mkdir(parents=True)
        secrets = self.home / "secrets/infrastructure/backup"
        secrets.mkdir(parents=True)
        (secrets / "restic.enc.yaml").touch()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        shutil.copy("bin/backup", self.bin)
        sops = self.bin / "sops"
        sops.write_text("""#!/bin/sh
[ -z "$RESTIC_HOST$AWS_PROFILE" ] || exit 1
export RESTIC_REPOSITORY=$HOME/repo RESTIC_PASSWORD=${PASSWORD-test}
for command do :; done; exec sh -c "$command"
""")
        sops.chmod(0o700)

    def cmd(self, *args, ok=True, **env):
        env["HOME"] = self.home
        env["PATH"] = f"{self.bin}:{getenv('PATH')}"
        result = subprocess.run(
            args, cwd=self.home, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(ok, result.returncode == 0, result.stdout)
        return result.stdout

    def test_restore(self):
        """Two versions - Restore only the requested folder and ID"""
        self.cmd("sops", "restic init")
        self.data.write_bytes(b"first")
        self.cmd("backup", "upload", RESTIC_HOST="x", AWS_PROFILE="x")
        self.data.write_bytes(b"second")
        self.cmd("backup", "upload")
        first, _ = json.loads(self.cmd("sops", SNAPSHOTS))

        self.cmd("backup", "download", "unifi", first["id"], ok=False)
        self.assertEqual(self.data.read_bytes(), b"second")
        self.cmd("backup", "download", "other", first["id"], ok=False)
        self.assertFalse((self.state / "other").exists())

        self.data.parent.rename(self.home / "saved")
        self.cmd("backup", "download", "unifi", first["id"])
        self.assertEqual(self.data.read_bytes(), b"first")

    def test_check(self):
        """Unreadable file - Save other folders and check damage"""
        self.cmd("sops", "restic init")
        tofu = self.state / "tofu"
        tofu.mkdir()
        (tofu / "broken").symlink_to("nowhere")
        (tofu / "state").write_bytes(randbytes(5000))
        self.data.touch(mode=0)
        out = self.cmd("backup", "upload", "unifi", "tofu", ok=False)
        self.assertIn("unifi/db", out)
        saved = json.loads(self.cmd("sops", SNAPSHOTS))
        self.assertEqual([v["tags"] for v in saved], [["tofu"]])
        self.assertIn("unifi", self.cmd("backup", "check", ok=False))

        self.data.parent.rename(self.home / "saved")
        self.cmd("backup", "check")
        packs = (self.home / "repo/data").glob("*/*")
        pack = max(packs, key=lambda path: path.stat().st_size)
        content = pack.read_bytes()
        pack.chmod(0o600)
        pack.write_bytes(bytes([content[0] ^ 1]) + content[1:])
        output = self.cmd("backup", "check", ok=False)
        self.assertIn(saved[0]["short_id"], output)
        self.assertIn("damaged", output)

        out = self.cmd("backup", "check", ok=False, PASSWORD="bad")
        self.assertIn("Password [FAILED]", out)

    def test_refusals(self):
        """Bad input - Reject names and links and never initialise"""
        (self.state / "link").symlink_to(self.data.parent)
        for name in ("unifi.old", "-bad", "../bad", "link"):
            error = self.cmd("backup", "upload", name, ok=False)
            self.assertIn(name, error)
        self.cmd("backup", "upload", "unifi", ok=False)
        self.assertFalse((self.home / "repo").exists())
