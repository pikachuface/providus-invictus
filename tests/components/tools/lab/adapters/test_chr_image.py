import hashlib
import os
import re
import stat
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.lab.adapters import chr_image, worker
from tools.lab.adapters.chr_image import open_disk


IMAGE = b"fresh disk"


class ChrImageTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "storage"
        self.directory = self.root / "runs" / "first"
        self.directory.mkdir(mode=0o700, parents=True)
        handle = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, handle)
        info = os.fstat(handle)
        self.identity = (info.st_dev, info.st_ino)

        images = self.root / "images/router-os"
        self.source = images / chr_image.IMAGE.name
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(IMAGE)
        self.source.chmod(0o444)

        fixture = patch.multiple(
            chr_image,
            IMAGE_BYTES=len(IMAGE),
            IMAGE_SHA256=hashlib.sha256(IMAGE).hexdigest(),
            CHUNK_BYTES=3,  # Exercise a shorter final read.
        )
        fixture.start()
        self.addCleanup(fixture.stop)

    def test_versions_match_the_prompt_and_provider_lock(self):
        chr_version = worker.CHR_PROMPT.split()[1].decode("ascii")
        self.assertEqual(
            chr_image.IMAGE.name, f"chr-{chr_version}.img"
        )

        lock = Path(
            "infrastructure/network/sites/home/open-tofu/"
            "router-os/.terraform.lock.hcl"
        ).read_text()
        provider, = re.findall(
            r'provider "[^"]+/terraform-routeros/routeros"'
            r'\s*\{([^}]*)\}',
            lock,
        )
        locked_version, = re.findall(
            r'^\s*version\s*=\s*"([^"]+)"', provider, re.MULTILINE
        )
        archive = chr_image.PROVIDER_ARCHIVE.name
        self.assertEqual(archive.split("_")[1], locked_version)

    def test_fresh_private_disk_per_boot_until_cleanup(self):
        with open_disk(self.directory, self.identity) as first:
            self.assertEqual(first.read(), IMAGE)
            first.seek(0)
            first.write(b"dirty disk")
        self.assertTrue(first.closed)

        with open_disk(self.directory, self.identity) as second:
            data = os.read(second.fileno(), len(IMAGE))
            self.assertEqual(data, IMAGE)
        self.assertTrue(second.closed)
        self.assertEqual(self.source.read_bytes(), IMAGE)

        files = list(self.directory.iterdir())
        self.assertCountEqual(
            [path.read_bytes() for path in files],
            [b"dirty disk", IMAGE],
        )
        for path in files:
            info = path.lstat()
            self.assertTrue(stat.S_ISREG(info.st_mode))
            self.assertEqual(info.st_nlink, 1)
            self.assertEqual(stat.S_IMODE(info.st_mode), 0o600)

    def assert_refused(self, directory):
        with self.assertRaises((OSError, ValueError)):
            with open_disk(directory, self.identity):
                self.fail("An unsafe disk reached the supervisor")

    def test_replaced_directory_refused_before_image_access(self):
        original = self.directory.rename(self.root / "original")
        self.directory.mkdir(mode=0o700)

        with patch.object(
            chr_image, "_source", wraps=chr_image._source
        ) as source:
            self.assert_refused(self.directory)
            source.assert_not_called()

        self.assertEqual(list(original.iterdir()), [])
        self.assertEqual(list(self.directory.iterdir()), [])
        self.assertEqual(self.source.read_bytes(), IMAGE)

    def test_both_device_and_inode_must_match(self):
        device, inode = self.identity
        for identity in ((device + 1, inode), (device, inode + 1)):
            with self.subTest(identity=identity):
                with self.assertRaises(ValueError):
                    with open_disk(self.directory, identity):
                        self.fail("Accepted a different directory")
                self.assertEqual(list(self.directory.iterdir()), [])

    def test_name_collision_preserves_the_previous_disk(self):
        with patch.object(
            chr_image.secrets, "token_hex", return_value="a"
        ):
            with open_disk(self.directory, self.identity) as disk:
                disk.write(b"dirty disk")
            self.assert_refused(self.directory)

        previous, = self.directory.iterdir()
        self.assertEqual(previous.read_bytes(), b"dirty disk")

    def test_symlinks_at_every_level(self):
        for path in (
            self.source,
            self.source.parent,
            self.root / "images",
            self.directory,
            self.directory.parent,
            self.root,
        ):
            with self.subTest(path=path):
                original = path.with_suffix(".original")
                path.rename(original)
                path.symlink_to(original)
                self.assert_refused(self.directory)
                self.assertEqual(list(self.directory.iterdir()), [])
                path.unlink()
                original.rename(path)

    def test_unsafe_grant(self):
        alias = self.directory / ".." / self.directory.name
        self.assert_refused(alias)
        self.directory.chmod(0o755)
        self.assert_refused(self.directory)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_reject_unsafe_source_before_creating_a_disk(self):
        for mode in (0o644, 0o464, 0o446):
            with self.subTest(mode=mode):
                self.source.chmod(mode)
                self.assert_refused(self.directory)

        self.source.chmod(0o444)
        os.link(self.source, self.root / "alias")
        self.assert_refused(self.directory)

        self.source.unlink()
        os.mkfifo(self.source, 0o400)
        self.assert_refused(self.directory)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_wrong_source_size_and_digest(self):
        self.source.unlink()
        self.source.write_bytes(IMAGE + b"extra")
        self.source.chmod(0o444)
        self.assert_refused(self.directory)
        self.assertEqual(list(self.directory.iterdir()), [])

        self.source.unlink()
        self.source.write_bytes(b"wrong disk")
        self.source.chmod(0o444)
        self.assert_refused(self.directory)

    def test_check_the_copy_even_when_the_source_is_correct(self):
        for data in (b"short", IMAGE + b"extra", b"wrong disk"):
            with self.subTest(data=data):
                def corrupt(source, disk):
                    disk.write(data)

                with patch.object(chr_image, "_copy", corrupt):
                    self.assert_refused(self.directory)
        self.assertEqual(self.source.read_bytes(), IMAGE)

    def test_valid_replacement_cannot_hide_a_bad_open_disk(self):
        def replace_copy(source, disk):
            disk.write(b"wrong disk")
            path, = self.directory.iterdir()
            path.rename(self.directory / "original")
            path.write_bytes(IMAGE)

        with patch.object(chr_image, "_copy", replace_copy):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                with open_disk(self.directory, self.identity):
                    self.fail("Verified the replacement by name")

    def test_disk_changes_during_verification(self):
        digest = chr_image._digest

        def append_after_read(disk):
            result = digest(disk)
            path, = self.directory.iterdir()
            with path.open("ab") as writer:
                writer.write(b"extra")
            return result

        with patch.object(chr_image, "_digest", append_after_read):
            self.assert_refused(self.directory)

    def test_tools_must_be_single_read_only_files(self):
        folder = self.root / "open-tofu"
        folder.mkdir()
        tofu = folder / "tofu"
        archive = folder / chr_image.PROVIDER_ARCHIVE.name
        tofu.write_bytes(b"tool")
        tofu.chmod(0o500)
        archive.write_bytes(b"archive")
        archive.chmod(0o400)

        def read_tools():
            with ExitStack() as stack:
                fds = chr_image.open_tools(
                    stack, self.directory, self.identity
                )
                return [os.read(fd, 10) for fd in fds]

        self.assertEqual(read_tools(), [b"tool", b"archive"])

        tofu.chmod(0o400)
        with self.assertRaisesRegex(ValueError, "tofu"):
            read_tools()
        tofu.chmod(0o500)

        archive.chmod(0o600)
        with self.assertRaises(ValueError):
            read_tools()

        archive.chmod(0o400)
        os.link(archive, folder / "alias")
        with self.assertRaises(ValueError):
            read_tools()

        archive.unlink()
        archive.symlink_to("alias")
        with self.assertRaises(ValueError):
            read_tools()

        archive.unlink()
        (folder / "alias").rename(archive)
        folder.rename(self.root / "other")
        folder.symlink_to("other")
        with self.assertRaises(OSError):
            read_tools()
