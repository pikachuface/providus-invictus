import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from ..fixtures.trial import Trial, observes


class SaveTests(Trial):
    def originals(self):
        return {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in self.files.rglob("*")
                if p.is_file()}

    @observes([True, "missing", True])
    def test_first_save_uses_checkout_recipient(self):
        from adapters.files import load
        from execution.save import set_value

        self.describe("ACCOUNT", "PASSWORD")
        other = self.home / "other.key"
        os.environ["SOPS_AGE_RECIPIENTS"] = self.make_key(other)
        file = load(self.root, "network/wifi")
        value = self.secret + " '\" $ % ü  "

        set_value(file, "ACCOUNT", value)
        del os.environ["SOPS_AGE_RECIPIENTS"]

        self.assertEqual(self.decrypt(), {"ACCOUNT": value})
        current = load(self.root, file.name)
        os.environ["SOPS_AGE_KEY_FILE"] = str(other)
        rejected = subprocess.run(["sops", "decrypt", self.encrypted], capture_output=True)
        return [self.encrypted.is_file(), current.states["PASSWORD"], rejected.returncode != 0]

    @observes([True, True, "empty"])
    def test_rename_delete_and_set(self):
        from adapters.files import load
        from execution.save import delete_entry, edit_entry, set_value

        self.describe("USER", "wan.ip", "BLANK")
        self.encrypt({"USER": self.secret, "wan": {"ip": self.other}, "BLANK": ""})
        file = load(self.root, "network/wifi")

        edit_entry(file, "wan.gateway", {"description": "Address"}, previous="USER")
        renamed = self.decrypt() == {"wan": {"gateway": self.secret, "ip": self.other}, "BLANK": ""}
        file = load(self.root, file.name)
        self.assertEqual(list(file.entries), ["wan.gateway", "wan.ip", "BLANK"])

        delete_entry(file, "wan.gateway")
        deleted = self.decrypt() == {"wan": {"ip": self.other}, "BLANK": ""}
        file = load(self.root, file.name)
        self.assertEqual(list(file.entries), ["wan.ip", "BLANK"])

        set_value(file, "wan.ip", self.secret)
        self.assertEqual(self.decrypt(), {"wan": {"ip": self.secret}, "BLANK": ""})
        return [renamed, deleted, load(self.root, file.name).states["BLANK"]]

    @observes([True, True, True, True])
    def test_template_comments_and_order(self):
        from adapters.files import load
        from execution.save import edit_entry

        self.template.write_text("""# Sample
secrets:
  FIRST:  # name
    description: old  # explain
  SECOND:
    description: keep
""")
        self.encrypt({"FIRST": self.secret})
        before = self.encrypted.stat()
        file = load(self.root, "network/wifi")
        self.key.unlink()

        edit_entry(file, "SECOND", {"description": "changed"}, previous="SECOND")
        current = load(self.root, file.name)
        self.assertEqual(current.entries["SECOND"]["description"], "changed")
        self.assertEqual(list(current.entries), ["FIRST", "SECOND"])
        self.assertEqual(before.st_ino, self.encrypted.stat().st_ino)
        return [comment in self.template.read_text() for comment in ("# Sample", "# name", "# explain")] + [
            before.st_mtime_ns == self.encrypted.stat().st_mtime_ns
        ]

    @observes(8)
    def test_collisions_and_reserved_names(self):
        from adapters.files import load
        from execution.save import edit_entry, set_value
        from models.entries import SecretError

        self.describe("USER", "EMPTY")
        self.encrypt({"USER": self.secret, "wan": {"ip": self.other}})
        file = load(self.root, "network/wifi")
        before = self.originals()

        refused = 0
        for name in ("EMPTY", "wan.ip", "wan", "USER.ip", "A_unencrypted", "A_unencrypted.ip"):
            with self.assertRaises(SecretError):
                edit_entry(file, name, {"description": "new"}, previous="USER")
            refused += 1
        for name in ("wan", "USER.ip"):
            with self.assertRaises(SecretError):
                set_value(file, name, self.other)
            refused += 1

        self.assertEqual(self.originals(), before)
        return refused

    @observes(["error", "killed", "full"])
    def test_preparation_failure(self):
        from adapters.files import load
        from execution.save import delete_entry
        from models.entries import SecretError

        self.describe("USER", "OTHER")
        self.encrypt({"USER": self.secret, "OTHER": self.other})
        file = load(self.root, "network/wifi")
        before = self.originals()
        real = shutil.which("sops")
        stub = self.launcher.with_name("sops")
        os.environ["PATH"] = str(stub.parent) + ":" + os.environ["PATH"]

        failures = []
        for reason, fault in (("error", "exit 1"), ("killed", "kill -KILL $$")):
            stub.write_text(f"""#!/bin/sh
if [ "$3" = encrypt ]; then
    cat >&2
    echo incomplete
    {fault}
fi
exec "{real}" "$@"
""")
            stub.chmod(0o700)
            with self.assertRaises(SecretError) as caught:
                delete_entry(file, "USER")
            self.assertNotIn(self.other, str(caught.exception))
            self.assertEqual(before, self.originals())
            failures.append(reason)

        stub.unlink()
        with patch("os.fsync", side_effect=OSError(28, "disk full")), self.assertRaises(SecretError):
            delete_entry(file, "USER")
        self.assertEqual(before, self.originals())
        self.assertEqual(self.decrypt(), {"USER": self.secret, "OTHER": self.other})
        return failures + ["full"]

    @observes([True, True])
    def test_concurrent_saves(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("FIRST", "SECOND")
        ready = Barrier(2, timeout=5)

        def save(key):
            file = load(self.root, "network/wifi")
            ready.wait()
            try:
                set_value(file, key, self.secret)
                return key
            except SecretError:
                return None

        with ThreadPoolExecutor(2) as pool:
            saved = set(pool.map(save, ["FIRST", "SECOND"])) - {None}
        return [bool(saved), self.decrypt() == dict.fromkeys(saved, self.secret)]

    @observes([True, True, True])
    def test_editor_changes_survive(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("USER")
        file = load(self.root, "network/wifi")
        self.encrypt({"USER": self.other})
        with self.assertRaises(SecretError):
            set_value(file, "USER", self.secret)
        value = self.decrypt() == {"USER": self.other}

        file = load(self.root, file.name)
        self.describe("EDITOR")
        with self.assertRaises(SecretError):
            set_value(file, "USER", self.secret)
        template = "EDITOR" in self.template.read_text()

        file = load(self.root, file.name)
        write = os.fsync

        def edit_during_save(descriptor):
            write(descriptor)
            self.describe("LATER")

        with patch("os.fsync", edit_during_save), self.assertRaises(SecretError):
            set_value(file, "USER", self.secret)
        self.assertEqual(self.decrypt(), {"USER": self.other})
        return [value, template, "LATER" in self.template.read_text()]

    @observes(8)
    def test_read_only(self):
        from adapters.files import load
        from execution.save import delete_entry, edit_entry, set_value, set_random
        from models.entries import SecretError

        self.encrypted = self.files / "backup/restic.enc.yaml"
        self.template = self.files / "backup/.templates/restic.yaml"
        self.template.parent.mkdir(parents=True)
        self.encrypt({"PASSWORD": self.secret})
        refused = 0

        for with_template in (False, True):
            if with_template:
                self.describe("PASSWORD")
            file = load(self.root, "backup/restic")
            before = self.originals()
            for operation in (
                lambda: set_value(file, "PASSWORD", self.other),
                lambda: set_random(file, "PASSWORD"),
                lambda: edit_entry(file, "NEW", {"description": "changed"}, previous="PASSWORD"),
                lambda: delete_entry(file, "PASSWORD"),
            ):
                with self.assertRaisesRegex(SecretError, "bin/backup rotate"):
                    operation()
                refused += 1
            self.assertEqual(before, self.originals())
        return refused

    @observes([True, True])
    def test_new_template_never_replaces_late_arrival(self):
        from execution.save import create
        from models.entries import SecretError

        link = os.link

        def create_just_before_publish(source, target):
            self.describe("EDITOR")
            link(source, target)

        with patch("os.link", create_just_before_publish), self.assertRaises(SecretError):
            create(self.root, "network/wifi")
        return ["EDITOR" in self.template.read_text(), list(self.originals()) == [self.template]]

    @observes([True, True])
    def test_successful_but_incorrect_encryption(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("USER")
        self.encrypt({"USER": self.secret})
        file = load(self.root, "network/wifi")
        before = self.originals()

        # A misconfigured rule can leave a well-formed file with a readable value.
        config = self.root / ".sops.yaml"
        config.write_text(config.read_text() + "    unencrypted_suffix: USER\n")
        with self.assertRaises(SecretError):
            set_value(file, "USER", self.other)
        clear = self.originals() == before

        # A successful command can also return an old, still decryptable document.
        with patch("execution.save.encrypt", return_value=self.encrypted.read_bytes()):
            with self.assertRaises(SecretError):
                set_value(file, "USER", self.other)
        return [clear, self.originals() == before]

    @observes([True, True])
    def test_delete_last_value(self):
        from adapters.files import load
        from execution.save import delete_entry

        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        file = load(self.root, "network/wifi")

        delete_entry(file, "ACCOUNT")
        return [self.decrypt() == {}, load(self.root, file.name).entries == {}]

    @observes([True, True])
    def test_comments_above_surviving_entry(self):
        from adapters.files import load
        from execution.save import delete_entry

        self.template.write_text("""secrets:
  FIRST:
    description: remove  # belongs to FIRST
  # Keep this with SECOND
  SECOND:
    description: next
""")
        delete_entry(load(self.root, "network/wifi"), "FIRST")

        result = self.template.read_text()
        return ["# Keep this with SECOND" in result, "belongs to FIRST" not in result]

    @observes(["new", "old"])
    def test_edit_one_of_two_shared_descriptions(self):
        from adapters.files import load
        from execution.save import edit_entry

        self.template.write_text("""secrets:
  FIRST: &common
    description: old
  SECOND: *common
""")
        file = load(self.root, "network/wifi")
        edit_entry(file, "FIRST", {"description": "new"}, previous="FIRST")

        current = load(self.root, file.name)
        return [fields["description"] for fields in current.entries.values()]

    @observes([True, True])
    def test_empty_group_cannot_be_overwritten(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("wan")
        self.encrypt({"wan": {}, "OTHER": self.secret})
        file = load(self.root, "network/wifi")
        before = self.originals()

        with self.assertRaises(SecretError):
            set_value(file, "wan", self.other)
        return [self.originals() == before, self.decrypt()["wan"] == {}]
