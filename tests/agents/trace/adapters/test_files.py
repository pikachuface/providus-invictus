from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.agents.trace.adapters.files import write_private


class PrivateFileTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.output = Path(temporary.name) / "evidence.json"

    def test_private_creation(self):
        """Files - Only the owner can read or change new evidence"""
        original = "Reviewed · Shipping\n"

        write_private(self.output, original)
        self.assertEqual(S_IMODE(self.output.stat().st_mode), 0o600)
        self.assertEqual(self.output.read_bytes(), original.encode())

        with self.assertRaises(FileExistsError):
            write_private(self.output, "Replacement")
        self.assertEqual(self.output.read_bytes(), original.encode())

    def test_output_symlink(self):
        """Files - Never create or replace a symlink target"""
        target = self.output.with_name("target")
        self.output.symlink_to(target)

        with self.assertRaises(FileExistsError):
            write_private(self.output, "New evidence")
        self.assertTrue(self.output.is_symlink())
        self.assertFalse(target.exists())

        target.write_text("Original")

        with self.assertRaises(FileExistsError):
            write_private(self.output, "Replacement")
        self.assertTrue(self.output.is_symlink())
        self.assertEqual(target.read_text(), "Original")
