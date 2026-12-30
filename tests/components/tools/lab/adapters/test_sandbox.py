import json
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase
from unittest.mock import patch

from tools.lab.adapters import chr_image, sandbox
from tools.lab.models import access, connections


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

    def test_plan_inputs_match_the_home_site(self):
        repo = Path.cwd()
        home = repo / "infrastructure/network/sites/home"
        router = home / "open-tofu/router-os"
        vlans = sorted((home / "vlans").glob("*.yaml"))
        sources = {
            *router.glob("*.tf"),
            *router.glob("*/*.tf"),
            router / ".terraform.lock.hcl",
            router / "first-run/console.rsc",
            *router.glob("*/authorities/*.crt"),
            home / "names.yaml",
            *vlans,
        }

        manifest = Path(__file__).with_name("manifest.json")
        files = json.loads(manifest.read_text())["files"]
        declared = files[Path(__file__).name]["inputs"]

        connections.validate({path.stem for path in vlans})
        inputs = sandbox.plan_inputs()
        self.assertEqual(set(inputs), sources)
        root = "/work/open-tofu/router-os"
        for name, target in (
            ("main.tf", f"{root}/main.tf"),
            ("routing/routes.tf", f"{root}/routing/routes.tf"),
            (".terraform.lock.hcl", f"{root}/.terraform.lock.hcl"),
            ("first-run/console.rsc", "/console.rsc"),
            ("first-run/imports.tf", f"{root}/imports.tf"),
        ):
            self.assertEqual(inputs[router / name], target)
        self.assertEqual(
            inputs[home / "vlans/trusted.yaml"],
            "/work/vlans/trusted.yaml",
        )

        for path in vlans:
            with self.subTest(vlan=path.name):
                self.assertIn(str(path.relative_to(repo)), declared)
                sandbox._network_settings(path.read_text())

    def test_existing_files_need_a_declaration(self):
        with patch.object(sandbox, "SCENARIO_MANIFEST") as manifest:
            manifest.read_text.return_value = (
                '{"files": {"renamed.py": {"inputs": []}}}'
            )
            self.assertEqual(sandbox.plan_inputs(), {})

    def test_plan_mounts_tools_and_filtered_copies(self):
        with (
            TemporaryDirectory() as folder,
            ExitStack() as pins,
            TemporaryFile() as disk,
            TemporaryFile() as tofu,
            TemporaryFile() as archive,
        ):
            module = Path(folder) / "main.tf"
            module.write_bytes(b"# Keep this comment.\n")
            names = Path(folder) / "names.yaml"
            names.write_text("domain: private.test\nnames: {}\n")
            vlan = Path(folder) / "trusted.yaml"
            vlan.write_text(
                "# Café network\n\n"
                "vlan_id: 90\n"
                "gateway: 10.10.90.1\n  # Local note\n"
                "devices:\n  example: {}\n"
            )
            servers = Path(folder) / "servers.yaml"
            servers.write_text(
                "vlan_id: 40\n"
                "gateway: 10.0.0.1\n"
                "devices:\n  example: {}\n"
            )
            inputs = {
                module: "/work/open-tofu/router-os/main.tf",
                names: "/work/names.yaml",
                vlan: "/work/vlans/trusted.yaml",
                servers: "/work/vlans/servers.yaml",
            }
            tools = tofu.fileno(), archive.fileno()
            with (
                patch.object(
                    sandbox, "plan_inputs", return_value=inputs
                ),
                patch.object(connections, "validate") as validate,
                patch.dict(access.DEVICES, {
                    "servers": {"stand-in": 9},
                }, clear=True),
                patch.object(
                    chr_image, "open_tools", return_value=tools
                ),
            ):
                mounts = sandbox.open_plan_mounts(pins, None, None)

                expected_vlans = {"trusted", "servers"}
                validate.assert_called_once_with(expected_vlans)

            package = (
                "/mirror/registry.opentofu.org/terraform-routeros/"
                f"routeros/{chr_image.PROVIDER_ARCHIVE.name}"
            )
            self.assertEqual(mounts[:2], [
                ("--ro-bind-fd", tools[0], "/tofu"),
                ("--ro-bind-fd", tools[1], package),
            ])
            copies = {}
            for option, fd, target in mounts[2:]:
                self.assertEqual(option, "--ro-bind-data")
                self.assertNotIn(target, copies)
                copies[target] = os.read(fd, os.fstat(fd).st_size)

            self.assertEqual(copies, {
                inputs[module]: b"# Keep this comment.\n",
                inputs[names]: (
                    b"domain: home.test\nnames:\n"
                    b"  servers: servers/gateway\n"
                    b"  trusted: trusted/gateway\n"
                ),
                inputs[vlan]: b"vlan_id: 90\ngateway: 10.10.90.1\n",
                inputs[servers]: (
                    b"vlan_id: 40\ngateway: 10.0.0.1\n"
                    b"devices:\n  stand-in:\n"
                    b"    ip_address: 10.0.0.9\n"
                    b"    mac_address: \"06:02:0a:00:00:09\"\n"
                    b"    address_assignment: dhcp\n"
                ),
            })

            fd = disk.fileno()
            expected = sandbox.command(
                MARKER, disk_fd=fd, console="identified"
            )
            actual = sandbox.command(
                MARKER, disk_fd=fd, console="applied", mounts=mounts
            )
        lab = Path(sandbox.__file__).parent.parent
        manifest = json.loads(sandbox.SCENARIO_MANIFEST.read_text())
        scenario, = manifest["files"].values()
        mounted = {
            str(Path(arg).relative_to(sandbox.REPOSITORY))
            for arg in actual if arg.startswith(f"{lab}/")
        }
        mounted.add("tools/lab/adapters/runtime.txt")
        self.assertFalse(mounted.difference(scenario["inputs"]))

        bindings = ["--tmpfs", "/tmp", "--tmpfs", "/work"]
        for option, descriptor, target in mounts:
            bindings.extend([option, str(descriptor), target])

        after_disk = expected.index(sandbox.worker.CHR_DISK) + 1
        expected[after_disk:after_disk] = bindings

        modules = []
        for path in (
            "models/first_plan.py",
            "adapters/open_tofu.py",
            "models/access.py",
            "models/connections.py",
            "models/packets.py",
            "adapters/traffic.py",
        ):
            modules.extend([
                "--ro-bind", str(lab / path), f"/tools/lab/{path}",
            ])

        before = expected.index("--remount-ro")
        expected[before:before] = modules
        expected[-1] = "applied"
        self.assertEqual(actual, expected)

    def test_unrecognised_vlan_layouts_are_refused(self):
        for manifest in (
            '{"devices": {"example": {}}}',
            "  vlan_id: 90\n  devices: {}",
            'vlan_id: 90\n"devices": {}',
            "devices:\n- example",
            (
                "dhcp_range:\n  start: 10.10.90.10\n"
                "  end: 10.10.90.20\n  devices:\n    example: {}"
            ),
            "devices: {example: {},\nother: {}}",
            "devices:\n{example: {}}",
            "devices:\n  example:\nip_address: 10.10.90.21",
            "gateway: 10.10.90.1 # example",
            (
                'devices:\n  printer:\n    note: "Old network\n'
                'gateway: 192.0.2.14\n# retired"'
            ),
            (
                'devices:\n  printer:\n    note: "Old network\n'
                "dhcp_range:\n  start: 192.0.2.10\n"
                '  end: 192.0.2.20\n# retired"'
            ),
            "devices:\n  example: {}\nvlan_id: 90",
            "devices:\n  example: {}\ndevices:",
            "# note\u2028devices: {example: {}}",
            "# note\x85devices: {example: {}}",
            "# note\u2029devices: {example: {}}",
            "camera: 10.10.90.21",
        ):
            with self.subTest(manifest=manifest):
                with self.assertRaises(ValueError):
                    sandbox._network_settings(manifest)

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
