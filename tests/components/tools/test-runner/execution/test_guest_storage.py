import stat
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from execution import guest_storage


class GuestStorageTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "guest disks"
        self.root.mkdir()
        self.mounts = self.base / "mountinfo"
        self.mounts.touch()
        mocked = patch.object(guest_storage, "MOUNTS", self.mounts)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.disks = guest_storage.GuestStorage(self.root, "trial")
        self.addCleanup(self.disks.close)

    def mount(self, path, mount_id=2):
        point = str(path).replace(" ", r"\040")
        with self.mounts.open("a") as stream:
            print(
                f"{mount_id} 1 8:1 /bind {point} rw - ext4 /dev/x rw",
                file=stream,
            )

    def test_setgid_on_mount_root(self):
        self.check_inherited_setgid(self.root)

    def test_setgid_on_existing_runs_directory(self):
        runs = self.root / "runs"
        runs.mkdir()
        self.check_inherited_setgid(runs)

    def check_inherited_setgid(self, parent):
        mount_id = guest_storage.visible_mount_id(self.root)
        self.mount(self.root, mount_id)
        parent.chmod(0o2755)

        folder = self.disks.prepare()
        self.assertEqual(0o700, stat.S_IMODE(folder.stat().st_mode))
        self.assertEqual(folder, self.disks.prepare())

        self.disks.cleanup()
        self.assertFalse(folder.exists())
        self.assertEqual(0o2755, stat.S_IMODE(parent.stat().st_mode))

    def test_hidden_mount_refuses_creation(self):
        self.mount(self.root, 2)
        self.mount(self.base, 3)

        covered = "mnt_id:\t3\n"
        with patch.object(Path, "read_text", return_value=covered):
            with self.assertRaisesRegex(OSError, "mount hidden"):
                self.disks.prepare()
        self.assertFalse((self.root / "runs").exists())

    def test_missing_mount_id_refuses_creation(self):
        self.mount(self.root)

        missing = "pos:\t0\n"
        with patch.object(Path, "read_text", return_value=missing):
            with self.assertRaisesRegex(OSError, "Missing visible"):
                self.disks.prepare()
        self.assertFalse((self.root / "runs").exists())

    def test_hidden_mount_refuses_cleanup(self):
        self.mount(self.root, 2)
        visible = "mnt_id:\t2\n"
        with patch.object(Path, "read_text", return_value=visible):
            disk = self.disks.prepare() / "disk"
            disk.touch()

        self.mount(self.base, 3)
        covered = "mnt_id:\t3\n"
        with patch.object(Path, "read_text", return_value=covered):
            with self.assertRaisesRegex(OSError, "mount hidden"):
                self.disks.cleanup()
        self.assertTrue(disk.is_file())

    def test_requires_exact_mount_including_bind(self):
        self.mount(self.base)
        with self.assertRaises(OSError):
            guest_storage.check_mount(self.root)

        mount_id = guest_storage.visible_mount_id(self.root)
        self.mount(self.root, mount_id)
        guest_storage.check_mount(self.root)
        self.assertFalse((self.root / "runs").exists())

    def test_rejects_redirects_and_nested_mounts(self):
        mount_id = guest_storage.visible_mount_id(self.root)
        self.mount(self.root, mount_id)
        alias = self.base / "alias"
        alias.symlink_to(self.root)
        self.mount(alias)
        for path in (alias, Path("relative"), alias / ".."):
            with self.subTest(path=path), self.assertRaises(OSError):
                guest_storage.check_mount(path)

        runs = self.root / "runs"
        runs.symlink_to(self.base)
        with self.assertRaises(OSError):
            guest_storage.check_mount(self.root)

        runs.unlink()
        self.mount(runs / "nested")
        with self.assertRaises(OSError):
            guest_storage.check_mount(self.root)
