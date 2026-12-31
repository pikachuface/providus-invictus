import json
import shutil
import subprocess
import unittest
from os import getenv
from pathlib import Path
from tempfile import TemporaryDirectory

TOFU = r"""#!/bin/sh
set -eu
[ "$1" != init ] || exit 0
state=$HOME/.local/state/open-tofu/backup
if [ "$1" = apply ]; then mkdir -p "$state"; fi
cd "$state"
case $1 in
    state)
        case $2 in
            list)
                [ -s terraform.tfstate ] || exit 1
                for slot in current previous; do
                    if [ -f "$slot" ]; then printf 'b2_application_key.restic["%s"]\n' "$slot"; fi
                done ;;
            pull) cat terraform.tfstate ;;
            mv) mv current previous ;;
        esac ;;
    apply)
        [ "$B2_APPLICATION_KEY_ID:$B2_APPLICATION_KEY" = "owner:master-secret" ]
        if [ ! -f current ]; then
            echo create >> "$HOME/events"
            grep -c create "$HOME/events" > current
        fi
        case $2 in
            -var=keep_previous_key=true|-var=keep_previous_key=false) ;;
            *) exit 1 ;;
        esac
        if [ -f previous ] && [ "$2" = "-var=keep_previous_key=false" ]; then
            echo "remove $(cat previous)" >> "$HOME/events"
            rm previous
        fi
        {
            printf '[{"application_key_id":"%s"}' "$(cat current)"
            if [ -f previous ]; then printf ',{"application_key_id": "%s"}' "$(cat previous)"; fi
            echo ']'
        } > terraform.tfstate ;;
    output)
        [ "$3" = restic_settings ]
        echo "RESTIC_REPOSITORY: $HOME/repo"
        echo "AWS_ACCESS_KEY_ID: '$(cat current)'"
        echo "AWS_SECRET_ACCESS_KEY: restricted-secret" ;;
    *) exit 1 ;;
esac
"""


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.state = self.home / ".local/state/open-tofu"
        self.state_file = self.state / "backup/terraform.tfstate"
        self.events = self.home / "events"
        self.encrypted = self.home / "secrets/infrastructure/backup/restic.enc.yaml"
        self.bin = self.home / "bin"
        self.bin.mkdir()
        shutil.copy("bin/backup", self.bin)
        config = self.home / "infrastructure/backup"
        (config / "open-tofu").mkdir(parents=True)
        shutil.copy("infrastructure/backup/rotate.sh", config)

        self.age = self.home / "age.key"
        self.cmd("age-keygen", "-o", self.age)
        recipient = self.cmd("age-keygen", "-y", self.age).strip()
        (self.home / ".sops.yaml").write_text(f"creation_rules:\n  - age: {recipient}\n")

        self.stub("tofu", TOFU)
        self.stub("keyctl", """#!/bin/sh
case $1 in
    search) echo 42 ;;
    pipe) printf 'owner:master-secret' ;;
    *) exit 1 ;;
esac
""")
        self.stub("restic", f"""#!/bin/sh
set -eu
if [ "$1" = cat ] && [ "$AWS_ACCESS_KEY_ID" = 2 ] && [ -f "$HOME/reject-key" ]; then
    echo "Storage rejected key 2"
    exit 1
fi
if [ "$1" = check ] && [ -f "$HOME/fail-check" ]; then
    echo "reject $AWS_ACCESS_KEY_ID" >> "$HOME/events"
    export RESTIC_PASSWORD=wrong
fi
"{shutil.which('restic')}" "$@"
if [ "$1" != cat ]; then echo "$1 $AWS_ACCESS_KEY_ID" >> "$HOME/events"; fi
""")

    def stub(self, name, script):
        path = self.bin / name
        path.write_text(script)
        path.chmod(0o700)

    def cmd(self, *args, ok=True):
        env = dict(HOME=self.home, PATH=f"{self.bin}:{getenv('PATH')}", SOPS_AGE_KEY_FILE=self.age)
        result = subprocess.run(args, cwd=self.home, env=env, text=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(ok, result.returncode == 0, result.stdout)
        self.assertNotIn("master-secret", result.stdout)
        return result.stdout

    def test_rotate(self):
        """Failed probe or check - Keep the old key and finish with the same new one"""
        # Answering no to the very first plan leaves an empty state file.
        self.state_file.parent.mkdir(parents=True)
        self.state_file.touch()
        self.cmd("backup", "rotate")
        self.assertNotIn("restricted-secret", self.encrypted.read_text())
        original = self.encrypted.read_bytes()

        rejected = self.home / "reject-key"
        rejected.touch()
        self.assertIn("Storage rejected key 2", self.cmd("backup", "rotate", ok=False))
        self.assertEqual(self.encrypted.read_bytes(), original)
        self.assertEqual(self.events.read_text().splitlines()[-1], "backup 1")
        rejected.unlink()

        pending = self.state_file.read_bytes()
        self.state_file.write_bytes(pending.replace(b'"1"', b'"10"'))
        self.assertIn("different restic keys", self.cmd("backup", "rotate", ok=False))
        self.assertEqual(self.encrypted.read_bytes(), original)
        self.state_file.write_bytes(pending)

        failure = self.home / "fail-check"
        failure.touch()
        self.assertIn("rotate again", self.cmd("backup", "rotate", ok=False))
        self.assertEqual((self.state / "backup/previous").read_text().strip(), "1")
        self.assertEqual(self.events.read_text().splitlines()[-3:], ["backup 2", "reject 2", "backup 2"])

        failure.unlink()
        self.cmd("backup", "rotate")
        events = self.events.read_text().splitlines()
        self.assertEqual(events.count("create"), 2)
        self.assertEqual(events[-4:], ["backup 2", "check 2", "remove 1", "backup 2"])

    def snapshot_ids(self):
        snapshots = self.cmd("sops", "exec-env", self.encrypted, "restic snapshots --json")
        return {snapshot["id"] for snapshot in json.loads(snapshots)}

    def test_stale_checkout(self):
        """Missing or old copies - Leave the keys, the encrypted file and the repository alone"""
        self.cmd("backup", "rotate")
        original = self.encrypted.read_bytes()
        events = self.events.read_bytes()
        self.state.rename(self.home / "saved")
        self.assertIn("download open-tofu", self.cmd("backup", "rotate", ok=False))
        self.assertFalse(self.state.exists())

        (self.home / "saved").rename(self.state)
        state = self.state_file.read_bytes()
        self.state_file.write_bytes(state.replace(b'"1"', b'"10"'))
        self.assertIn("download open-tofu", self.cmd("backup", "rotate", ok=False))
        self.assertEqual(self.encrypted.read_bytes(), original)
        self.assertEqual(self.events.read_bytes(), events)

        self.state_file.write_bytes(state)
        snapshots = self.snapshot_ids()
        events = self.events.read_bytes()
        self.encrypted.unlink()
        self.assertIn("Wrong repository password", self.cmd("backup", "rotate", ok=False))
        self.assertFalse(self.encrypted.exists())
        self.assertEqual(self.events.read_bytes(), events)
        self.encrypted.write_bytes(original)
        self.assertEqual(self.snapshot_ids(), snapshots)
