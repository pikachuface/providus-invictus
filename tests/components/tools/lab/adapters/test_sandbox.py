import os
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase
from unittest.mock import patch

from tools.lab.adapters import sandbox


MARKER = "1234567890abcdef"


class SandboxTests(TestCase):
    def setUp(self):
        # Offline checks need no installed lab tools or privileges.
        for name in ("getuid", "geteuid"):
            user = patch.object(
                sandbox.os, name, return_value=1000, create=True
            )
            user.start()
            self.addCleanup(user.stop)

        files = patch.object(
            sandbox,
            "runtime_file",
            side_effect=sandbox.RUNTIME.joinpath,
        )
        files.start()
        self.addCleanup(files.stop)

    def test_only_fixed_worker_requests(self):
        for fault in ("", "extra-link", "swap"):
            argv = sandbox.command(MARKER, fault)
            self.assertEqual(argv[0], "/usr/bin/bwrap")
            self.assertEqual(argv[argv.index("--") + 1:], [
                "/usr/bin/python3",
                "-ISB",
                "/worker.py",
                MARKER,
                fault,
            ])

        for marker in ("", "0" * 17, "g" * 16, MARKER + "\n", None):
            with self.subTest(marker=marker):
                with self.assertRaises(ValueError):
                    sandbox.command(marker)

        with self.assertRaises(ValueError):
            sandbox.command(MARKER, "--share-net")

    def test_chr_adds_only_a_private_disk_and_read_only_bios(self):
        diskless = sandbox.command(MARKER)
        self.assertNotIn("--bind-fd", diskless)
        self.assertNotIn("/usr/share/qemu/bios-256k.bin", diskless)

        with TemporaryFile() as disk:
            fd = disk.fileno()
            argv = sandbox.command(MARKER, disk_fd=fd)

        expected = diskless + ["chr"]
        before = expected.index("--remount-ro")
        expected[before:before] = [
            "--ro-bind", "/usr/share/qemu/bios-256k.bin", "/bios.bin",
            "--bind-fd", str(fd), "/disk.raw",
        ]
        self.assertEqual(argv, expected)

    def test_chr_never_binds_directories_or_standard_pipes(self):
        with TemporaryDirectory() as directory:
            folder = os.open(directory, os.O_RDONLY)
            try:
                for fd in (folder, -1, 0, 1, 2, True, "3", 3.5):
                    with self.subTest(fd=fd):
                        with self.assertRaises(ValueError):
                            sandbox.command(MARKER, disk_fd=fd)
            finally:
                os.close(folder)

    def test_console_adds_only_two_read_only_python_files(self):
        lab = Path(sandbox.__file__).parent.parent
        mounts = []
        for path in (
            "models/chr_interfaces.py",
            "adapters/chr_console.py",
        ):
            mounts.extend([
                "--ro-bind", str(lab / path), f"/tools/lab/{path}",
            ])

        with TemporaryFile() as disk:
            fd = disk.fileno()
            expected = sandbox.command(MARKER, disk_fd=fd)
            before = expected.index("--remount-ro")
            expected[before:before] = mounts

            for goal in ("authenticated", "identified"):
                argv = sandbox.command(
                    MARKER, disk_fd=fd, console=goal
                )
                self.assertEqual(argv, expected[:-1] + [goal])

    def test_console_requires_disk_and_exact_fault_free_goal(self):
        with TemporaryFile() as disk:
            fd = disk.fileno()

            for fault, descriptor, goal in (
                ("", None, "authenticated"),
                ("", None, "identified"),
                ("swap", fd, "authenticated"),
                ("extra-link", fd, "identified"),
                ("", fd, "chr"),
                ("", fd, "identified\n"),
                ("", fd, None),
                ("", fd, False),
            ):
                with self.subTest(goal=goal, fault=fault):
                    with self.assertRaises(ValueError):
                        sandbox.command(
                            MARKER, fault,
                            disk_fd=descriptor, console=goal,
                        )

    def test_chr_rejects_synthetic_faults(self):
        with TemporaryFile() as disk:
            fd = disk.fileno()
            for fault in ("extra-link", "swap"):
                with self.assertRaises(ValueError):
                    sandbox.command(MARKER, fault, disk_fd=fd)

    def test_private_namespaces_and_only_runtime_mounts(self):
        argv = sandbox.command(MARKER)

        for option in (
            "--die-with-parent",
            "--as-pid-1",
            "--unshare-all",
            "--unshare-user",
            "--new-session",
            "--clearenv",
        ):
            self.assertIn(option, argv)
        self.assertNotIn("--share-net", argv)
        self.assertNotIn("--bind", argv)
        self.assertNotIn("--dev", argv)
        self.assertEqual(argv[argv.index("--proc") + 1], "/proc")

        def values(flag):
            return [
                argv[i + 1] for i, arg in enumerate(argv)
                if arg == flag
            ]

        self.assertCountEqual(values("--cap-add"), [
            "CAP_NET_ADMIN",
            "CAP_SYS_ADMIN",
        ])
        self.assertCountEqual(values("--dev-bind"), [
            "/dev/null",
            "/dev/kvm",
            "/dev/net/tun",
        ])

        worker = Path(sandbox.__file__).with_name("worker.py")
        files = values("--ro-bind")
        self.assertIn(str(worker), files)
        self.assertIn("/usr/bin/qemu-system-x86_64", files)
        for name in files:
            if name in (
                str(worker),
                "/usr/bin/python3",
                "/usr/bin/ip",
                "/usr/bin/qemu-system-x86_64",
            ):
                continue
            path = Path(name)
            self.assertIn(Path("/usr/lib64"), path.parents)
            self.assertNotIn("site-packages", path.parts)
            self.assertNotIn("..", path.parts)
            if not name.endswith(".py"):
                self.assertIn(".so", path.name)


class RuntimeTests(TestCase):
    def test_only_existing_regular_files_inside_runtime(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "runtime"
            root.mkdir()
            folder = root / "modules"
            folder.mkdir()
            library = folder / "module.so"
            library.touch()
            with patch.object(sandbox, "RUNTIME", root):
                self.assertEqual(
                    sandbox.runtime_file("modules/module.so"),
                    library,
                )

                for invalid in (
                    "",
                    ".",
                    "./modules/module.so",
                    "modules/./module.so",
                    "modules//module.so",
                    "modules/../modules/module.so",
                    str(library),
                    "modules",
                    "missing.so",
                ):
                    with self.subTest(name=invalid):
                        with self.assertRaises(ValueError):
                            sandbox.runtime_file(invalid)

    def test_symlinks_must_stay_inside_runtime(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / "runtime"
            root.mkdir()
            target = root / "versioned.so"
            target.touch()
            (root / "inside.so").symlink_to(target)
            outside = base / "outside.so"
            outside.touch()
            (root / "escape.so").symlink_to(outside)
            (root / "indirect.so").symlink_to(root / "escape.so")

            with patch.object(sandbox, "RUNTIME", root):
                self.assertEqual(
                    sandbox.runtime_file("inside.so"), target
                )
                with self.assertRaises(ValueError):
                    sandbox.runtime_file("indirect.so")
