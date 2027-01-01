import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError
from unittest.mock import patch

from ..fixtures.trial import Trial, observes


class SaveTests(Trial):
    def originals(self):
        return {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in self.files.rglob("*")
                if p.is_file()}

    @observes({"created": True, "password_state": "missing", "other_key_refused": True})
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
        return {
            "created": self.encrypted.is_file(),
            "password_state": current.states["PASSWORD"],
            "other_key_refused": rejected.returncode != 0,
        }

    @observes({
        "rename_kept_siblings": True,
        "delete_kept_siblings": True,
        "blank_state": "empty",
    })
    def test_changing_one_entry_keeps_the_others(self):
        from adapters.files import load
        from execution.save import delete_entry, save_template_entry, set_value

        self.describe("USER", "wan.ip", "BLANK")
        self.encrypt({"USER": self.secret, "wan": {"ip": self.other}, "BLANK": ""})
        file = load(self.root, "network/wifi")

        save_template_entry(file, "wan.gateway", {"description": "Address"}, previous="USER")
        renamed = self.decrypt() == {"wan": {"gateway": self.secret, "ip": self.other}, "BLANK": ""}
        file = load(self.root, file.name)
        self.assertEqual(list(file.entries), ["wan.gateway", "wan.ip", "BLANK"])

        delete_entry(file, "wan.gateway")
        deleted = self.decrypt() == {"wan": {"ip": self.other}, "BLANK": ""}
        file = load(self.root, file.name)
        self.assertEqual(list(file.entries), ["wan.ip", "BLANK"])

        set_value(file, "wan.ip", self.secret)
        self.assertEqual(self.decrypt(), {"wan": {"ip": self.secret}, "BLANK": ""})
        return {
            "rename_kept_siblings": renamed,
            "delete_kept_siblings": deleted,
            "blank_state": load(self.root, file.name).states["BLANK"],
        }

    @observes({
        "file_comment": True,
        "name_comment": True,
        "field_comment": True,
        "values_untouched": True,
    })
    def test_template_comments_and_order(self):
        from adapters.files import load
        from execution.save import save_template_entry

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

        save_template_entry(file, "SECOND", {"description": "changed"}, previous="SECOND")
        current = load(self.root, file.name)
        self.assertEqual(current.entries["SECOND"]["description"], "changed")
        self.assertEqual(list(current.entries), ["FIRST", "SECOND"])
        self.assertEqual(before.st_ino, self.encrypted.stat().st_ino)
        template = self.template.read_text()
        return {
            "file_comment": "# Sample" in template,
            "name_comment": "# name" in template,
            "field_comment": "# explain" in template,
            "values_untouched": before.st_mtime_ns == self.encrypted.stat().st_mtime_ns,
        }

    @observes({"originals_intact": True})
    def test_collisions_and_reserved_names(self):
        from adapters.files import load
        from execution.save import save_template_entry, set_value
        from models.entries import SecretError

        self.describe("USER", "EMPTY")
        self.encrypt({"USER": self.secret, "wan": {"ip": self.other}})
        file = load(self.root, "network/wifi")
        before = self.originals()

        for name in ("EMPTY", "wan.ip", "wan", "USER.ip", "A_unencrypted", "A_unencrypted.ip"):
            with self.assertRaises(SecretError, msg=f"Rename to {name} was accepted"):
                save_template_entry(file, name, {"description": "new"}, previous="USER")
        for name in ("wan", "USER.ip"):
            with self.assertRaises(SecretError, msg=f"Setting {name} was accepted"):
                set_value(file, name, self.other)

        return {"originals_intact": self.originals() == before}

    @observes(["error", "killed", "full"])
    def test_failed_save_leaves_both_files_unchanged(self):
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
            with self.assertRaises(SecretError, msg=f"Deletion succeeded despite SOPS failure ({reason})") as caught:
                delete_entry(file, "USER")
            self.assertNotIn(self.other, str(caught.exception))
            self.assertEqual(before, self.originals(), f"Files changed after SOPS failed ({reason})")
            failures.append(reason)

        stub.unlink()
        with patch("os.fsync", side_effect=OSError(28, "disk full")), self.assertRaises(SecretError):
            delete_entry(file, "USER")
        self.assertEqual(before, self.originals(), "Files changed when the disk filled up")
        self.assertEqual(self.decrypt(), {"USER": self.secret, "OTHER": self.other})
        return failures + ["full"]

    @observes({"file_created": True, "acknowledged_edits_kept": True})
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
        return {
            "file_created": bool(saved),
            "acknowledged_edits_kept": self.decrypt() == dict.fromkeys(saved, self.secret),
        }

    @observes({"external_value": True, "external_template": True, "late_edit": True})
    def test_editor_changes_survive(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("USER")
        file = load(self.root, "network/wifi")
        self.encrypt({"USER": self.other})
        with self.assertRaises(SecretError, msg="Save ignored a newly created encrypted file"):
            set_value(file, "USER", self.secret)
        value = self.decrypt() == {"USER": self.other}

        file = load(self.root, file.name)
        self.describe("EDITOR")
        with self.assertRaises(SecretError, msg="Save ignored a template edit made before saving"):
            set_value(file, "USER", self.secret)
        template = "EDITOR" in self.template.read_text()

        file = load(self.root, file.name)
        write = os.fsync

        def edit_during_save(descriptor):
            write(descriptor)
            self.describe("LATER")

        with patch("os.fsync", edit_during_save), self.assertRaises(
            SecretError, msg="Save ignored a template edit made while writing the copy"
        ):
            set_value(file, "USER", self.secret)
        self.assertEqual(self.decrypt(), {"USER": self.other})
        return {
            "external_value": value,
            "external_template": template,
            "late_edit": "LATER" in self.template.read_text(),
        }

    @observes({"with_template": True, "without_template": True})
    def test_backup_cannot_be_edited(self):
        from adapters.files import load
        from execution.save import delete_entry, save_template_entry, set_value, set_random
        from models.entries import SecretError

        self.encrypted = self.files / "backup/restic.enc.yaml"
        self.template = self.files / "backup/.templates/restic.yaml"
        self.template.parent.mkdir(parents=True)
        self.encrypt({"PASSWORD": self.secret})

        unchanged = {}
        for with_template in (False, True):
            if with_template:
                self.describe("PASSWORD")
            file = load(self.root, "backup/restic")
            before = self.originals()
            for action, operation in {
                "edit": lambda: set_value(file, "PASSWORD", self.other),
                "random": lambda: set_random(file, "PASSWORD"),
                "rename": lambda: save_template_entry(
                    file, "NEW", {"description": "changed"}, previous="PASSWORD",
                ),
                "delete": lambda: delete_entry(file, "PASSWORD"),
            }.items():
                with self.assertRaisesRegex(SecretError, "bin/backup rotate",
                                            msg=f"{action} accepted with template={with_template}"):
                    operation()
            label = "with_template" if with_template else "without_template"
            unchanged[label] = self.originals() == before
        return unchanged

    @observes({"editor_won": True, "no_copy_left": True})
    def test_new_template_never_replaces_late_arrival(self):
        from execution.save import create
        from models.entries import SecretError

        link = os.link

        def create_just_before_publish(source, target):
            self.describe("EDITOR")
            link(source, target)

        with patch("os.link", create_just_before_publish), self.assertRaises(SecretError):
            create(self.root, "network/wifi")
        return {
            "editor_won": "EDITOR" in self.template.read_text(),
            "no_copy_left": list(self.originals()) == [self.template],
        }

    @observes({"plaintext_refused": True, "stale_values_refused": True})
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
        with self.assertRaises(SecretError, msg="Save accepted readable USER from SOPS"):
            set_value(file, "USER", self.other)
        clear = self.originals() == before

        # A successful command can also return an old, still decryptable document.
        with patch("execution.save.encrypt", return_value=self.encrypted.read_bytes()):
            with self.assertRaises(SecretError, msg="Save accepted the old value of USER"):
                set_value(file, "USER", self.other)
        return {
            "plaintext_refused": clear,
            "stale_values_refused": self.originals() == before,
        }

    @observes({"values_empty": True, "template_empty": True})
    def test_delete_last_value(self):
        from adapters.files import load
        from execution.save import delete_entry

        self.describe("ACCOUNT")
        self.encrypt({"ACCOUNT": self.secret})
        file = load(self.root, "network/wifi")

        delete_entry(file, "ACCOUNT")
        return {
            "values_empty": self.decrypt() == {},
            "template_empty": load(self.root, file.name).entries == {},
        }

    @observes({"next_comment_kept": True, "deleted_comment_gone": True})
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
        return {
            "next_comment_kept": "# Keep this with SECOND" in result,
            "deleted_comment_gone": "belongs to FIRST" not in result,
        }

    @observes(["new", "old"])
    def test_edit_one_of_two_shared_descriptions(self):
        from adapters.files import load
        from execution.save import save_template_entry

        self.template.write_text("""secrets:
  FIRST: &common
    description: old
  SECOND: *common
""")
        file = load(self.root, "network/wifi")
        save_template_entry(file, "FIRST", {"description": "new"}, previous="FIRST")

        current = load(self.root, file.name)
        return [fields["description"] for fields in current.entries.values()]

    @observes({"files_unchanged": True, "group_kept": True})
    def test_empty_group_cannot_be_overwritten(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("wan")
        self.encrypt({"wan": {}, "OTHER": self.secret})
        file = load(self.root, "network/wifi")
        before = self.originals()

        with self.assertRaises(SecretError, msg="Save allowed a value to replace the empty wan group"):
            set_value(file, "wan", self.other)
        return {
            "files_unchanged": self.originals() == before,
            "group_kept": self.decrypt()["wan"] == {},
        }

    @observes({"copy_prepared": False, "originals_intact": True})
    def test_readable_value_that_looks_encrypted_never_reaches_disk(self):
        from adapters.files import load
        from adapters.writes import prepare
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("USER")
        self.encrypt({"USER": self.secret})
        file = load(self.root, "network/wifi")
        before = self.originals()
        with (self.root / ".sops.yaml").open("a") as config:
            config.write("    unencrypted_suffix: USER\n")

        with patch("execution.save.prepare", wraps=prepare) as copy:
            with self.assertRaises(SecretError) as caught:
                set_value(file, "USER", "ENC[example]")
        for part in ("network/wifi", ".sops.yaml", "Nothing was saved"):
            self.assertIn(part, str(caught.exception))
        return {"copy_prepared": copy.called, "originals_intact": self.originals() == before}

    @observes({"comment": True, "number": True, "zero": True, "false": True, "timestamp": True})
    def test_non_text_files_allow_show_and_description_only(self):
        from adapters.files import load
        from execution.save import delete_entry, read_value, save_template_entry, set_value
        from models.entries import SecretError

        protected = {}
        for kind, extra in (
            ("comment", "# Private note"),
            ("number", "OTHER: 12.0"),
            ("zero", "OTHER: 0"),
            ("false", "OTHER: false"),
            ("timestamp", "OTHER: 2026-03-01T10:00:00Z"),
        ):
            self.describe("USER")
            self.encrypt_document(f'USER: "{self.secret}"\n{extra}\n', "yaml")
            file = load(self.root, "network/wifi")
            self.assertTrue(read_value(file, "USER") == self.secret, kind)
            save_template_entry(file, "USER", {"description": "changed"}, previous="USER")
            file = load(self.root, file.name)
            self.assertEqual(file.entries["USER"]["description"], "changed")
            before = self.originals()

            with self.assertRaisesRegex(SecretError, "sops edit", msg=kind):
                set_value(file, "USER", self.other)
            with self.assertRaisesRegex(SecretError, "sops edit", msg=kind):
                delete_entry(file, "USER")
            with self.assertRaisesRegex(SecretError, "sops edit", msg=kind):
                save_template_entry(file, "NEW", {"description": "new"}, previous="USER")
            protected[kind] = self.originals() == before
        return protected

    @observes({"details": True, "random_length": True, "rename": True})
    def test_clearing_last_field_keeps_comment_above_next_entry(self):
        from adapters.files import load
        from execution.save import save_template_entry

        kept = {}
        for action, field, name in (
            ("details", "details: optional", "FIRST"),
            ("random_length", "random_length: 15", "FIRST"),
            ("rename", "details: |\n      optional", "RENAMED"),
        ):
            self.template.write_text(f"""secrets:
  FIRST:
    description: old
    {field}
  # Keep with SECOND
  SECOND:
    description: next
""")
            file = load(self.root, "network/wifi")
            save_template_entry(file, name, {"description": "updated"}, previous="FIRST")
            current = load(self.root, file.name)
            self.assertEqual(list(current.entries), [name, "SECOND"])
            self.assertEqual(current.entries[name], {"description": "updated"})
            lines = [line.strip() for line in self.template.read_text().splitlines()]
            kept[action] = lines[lines.index("SECOND:") - 1] == "# Keep with SECOND"
            self.assertLessEqual(lines.count("# Keep with SECOND"), 1)
        return kept

    @observes({"saved": True, "can_reopen": True})
    def test_first_save_survives_failed_cleanup(self):
        from adapters.files import load
        from execution.save import set_value

        self.describe("USER")
        file = load(self.root, "network/wifi")
        with patch("pathlib.Path.unlink", side_effect=PermissionError):
            set_value(file, "USER", self.secret)

        return {
            "saved": self.decrypt() == {"USER": self.secret},
            "can_reopen": load(self.root, file.name).ready,
        }

    @observes({"one_writer_saved": True, "all_acknowledged_edits_kept": True})
    def test_concurrent_edits_keep_every_acknowledged_change(self):
        from adapters.files import load
        from execution.save import ReloadRequired, set_value

        self.describe("FIRST", "SECOND")
        self.encrypt({"FIRST": "old", "SECOND": "old"})
        file = load(self.root, "network/wifi")
        changes = {"FIRST": self.secret, "SECOND": self.other}
        replace = os.replace
        both_ready = Barrier(2, timeout=1)

        def replace_together(source, target):
            # With the lock, only one writer can reach replacement before the first save ends.
            try:
                both_ready.wait()
            except BrokenBarrierError:
                pass
            replace(source, target)

        def edit(name):
            try:
                set_value(file, name, changes[name])
                return name
            except ReloadRequired:
                return None

        with patch("os.replace", replace_together), ThreadPoolExecutor(2) as pool:
            saved = set(pool.map(edit, changes)) - {None}
        expected = {key: changes[key] if key in saved else "old" for key in changes}
        return {
            "one_writer_saved": len(saved) == 1,
            "all_acknowledged_edits_kept": self.decrypt() == expected,
        }

    @observes({"inline": True, "before": True, "after": True})
    def test_comments_added_after_encryption_prevent_value_changes(self):
        from adapters.files import load
        from execution.save import set_value
        from models.entries import SecretError

        self.describe("ACCOUNT", "OTHER")
        self.encrypt({"ACCOUNT": self.secret, "OTHER": self.other})
        document = self.encrypted.read_text()
        preserved = {}
        for placement, edited in (
            ("inline", document.replace("\n", "  # keep this\n", 1)),
            ("before", "# keep this\n" + document),
            ("after", document + "\n# keep this\n"),
        ):
            self.encrypted.write_text(edited)
            file = load(self.root, "network/wifi")
            before = self.originals()

            with self.assertRaisesRegex(SecretError, "sops edit", msg=placement):
                set_value(file, "OTHER", self.secret)
            preserved[placement] = self.originals() == before and "# keep this" in self.encrypted.read_text()
        return preserved
