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

    def mount(self, path):
        point = str(path).replace(" ", r"\040")
        with self.mounts.open("a") as stream:
            print(f"5 2 8:1 /bind {point} rw - ext4 /dev/x rw",
                  file=stream)

    def test_requires_exact_mount_including_bind(self):
        self.mount(self.base)
        with self.assertRaises(OSError):
            guest_storage.check_mount(self.root)

        self.mount(self.root)
        guest_storage.check_mount(self.root)
        self.assertFalse((self.root / "runs").exists())

    def test_rejects_redirects_and_nested_mounts(self):
        self.mount(self.root)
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
