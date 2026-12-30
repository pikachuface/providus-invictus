import io
import signal
import socket
import subprocess
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from tests.components.tools.lab.adapters import test_chr_console
from tools.lab.adapters import chr_console, worker
from tools.lab.execution.supervisor import MAX_LINE, console_failure
from tools.lab.models import chr_interfaces


MARKER = "0123456789abcdef"
SPARE_BYTES = 1024
CHR_PROMPT = worker.CHR_PROMPT


class WorkerTests(TestCase):
    def test_network_requires_one_tap_per_wired_port(self):
        for taps in ([11, 12], [11, 12, 13, 14]):
            with self.subTest(count=len(taps)):
                with self.assertRaisesRegex(ValueError, "TAP count"):
                    worker.network_arguments(taps)

    def test_direct_invocation_fails_before_setup(self):
        result = subprocess.run(
            [
                sys.executable,
                "-ISB",
                str(Path(worker.__file__)),
                MARKER,
                "",
            ],
            input=b"continue\n",
            capture_output=True,
            env={},
            timeout=3,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"sandbox", result.stderr)
        self.assertNotIn(MARKER.encode(), result.stderr)

    def test_wrong_namespace_even_with_identical_tap_names(self):
        endpoints = [22, 33, 44]

        worker.check_bindings(11, endpoints, [22, 33, 44])
        with self.assertRaisesRegex(worker.Refused, "^swap$"):
            worker.check_bindings(11, endpoints, [33, 22, 44])

        for invalid in (
            [11, 33, 44],
            [22, 22, 44],
            [22, 33],
        ):
            with self.assertRaises(ValueError):
                worker.check_bindings(11, invalid, invalid)
            with self.assertRaises(ValueError):
                worker.check_bindings(11, endpoints, invalid)

    def test_extra_link_only_for_exact_synthetic_attachment(self):
        local = {"ifname": "lo", "flags": ["LOOPBACK"]}
        tap = {"ifname": "tap0", "flags": []}
        extra = {"ifname": "extra", "flags": []}

        worker.check_links([local], endpoint=False)
        worker.check_links([tap, local], endpoint=True)

        with self.assertRaisesRegex(worker.Refused, "^extra-link$"):
            worker.check_links([local, tap, extra], endpoint=True)

        for invalid in (
            [local],
            [tap, tap],
            [local, tap, {"ifname": "other", "flags": []}],
            [local, dict(tap, master="bridge")],
            [local, dict(tap, addr_info=[{"family": "inet6"}])],
            [dict(local, flags=[]), tap],
        ):
            with self.subTest(links=invalid):
                with self.assertRaises(ValueError):
                    worker.check_links(invalid, endpoint=True)

        with self.assertRaises(ValueError):
            worker.check_links([local, tap], endpoint=False)

    def test_routes_in_any_table_prevent_boot(self):
        for family in ("-4", "-6"):
            def query(*args):
                if family in args and args[-2:] == ("table", "all"):
                    return [{"dst": "default"}]
                return []

            with patch.object(worker, "ip", query):
                with self.assertRaisesRegex(ValueError, "route"):
                    worker.check_routes()

    def test_guest_requires_exact_marker_and_live_process(self):
        expected = MARKER.encode() + b"\n"

        worker.check_marker(expected, MARKER, None)
        for actual, status in (
            (expected, 0),
            (expected, 1),
            (b"", None),
            (expected[:-1], None),
            (b"other" + expected, None),
            (expected + b"extra", None),
        ):
            with self.assertRaises(ValueError):
                worker.check_marker(actual, MARKER, status)

    def test_reset_vector_emits_only_the_challenge_then_halts(self):
        image = worker.firmware(MARKER)
        self.assertEqual(len(image), 65536)

        reset = len(image) - 16
        self.assertEqual(image[reset], 0xE9)
        jump = image[reset + 1:reset + 3]
        offset = int.from_bytes(jump, "little", signed=True)
        start = reset + 3 + offset
        self.assertEqual(image[start], 0xFA)

        output = bytearray()
        for index in range(start + 1, reset - 3, 4):
            load, value, out, port = image[index:index + 4]
            self.assertEqual((load, out, port), (0xB0, 0xE6, 0xE9))
            output.append(value)
        self.assertEqual(output, b"0123456789abcdef\n")
        self.assertEqual(image[reset - 3:reset], b"\xf4\xeb\xfd")

    def test_fixed_diskless_kvm_with_three_tap_backends(self):
        args = worker.guest_arguments(19, [11, 12, 13])

        self.assertEqual(args[0], "/usr/bin/qemu-system-x86_64")
        self.assertIn("pc,accel=kvm", args)
        self.assertIn("-nodefaults", args)
        self.assertIn("-no-user-config", args)
        self.assertIn("/proc/self/fd/19", args)
        self.assertIn("isa-debugcon,chardev=marker,iobase=0xe9", args)
        for option in ("-serial", "-display", "-monitor"):
            self.assertEqual(args[args.index(option) + 1], "none")
        for option in ("-drive", "-blockdev", "-net", "-nic"):
            self.assertNotIn(option, args)
        backends = [
            args[i + 1] for i, value in enumerate(args)
            if value == "-netdev"
        ]
        self.assertCountEqual(backends, [
            "tap,id=port2,fd=11,vhost=off",
            "tap,id=port3,fd=12,vhost=off",
            "tap,id=port4,fd=13,vhost=off",
        ])
        for port in (2, 3, 4):
            device = f"e1000,netdev=port{port},romfile=,rombar=0"
            self.assertIn(device, args)


class WorkerFixture(TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        replace = self.stack.enter_context
        self.output = replace(redirect_stdout(io.StringIO()))
        self.source = replace(patch.object(worker.sys, "stdin"))
        replace(patch.object(worker, "check_sandbox"))
        self.pipes = replace(patch.object(worker, "check_pipes"))
        self.drop = replace(patch.object(worker, "drop_privileges"))
        self.launch = replace(patch.object(subprocess, "Popen"))
        self.wait = replace(patch.object(worker, "wait_for_shutdown"))
        guest = self.launch.return_value
        guest.poll.return_value = None
        guest.wait.return_value = 0

    def assert_guest_launch(self, *, port2, port3, port4):
        self.launch.assert_called_once()
        args = self.launch.call_args.args[0]

        def values(option):
            return [
                args[i + 1] for i, arg in enumerate(args)
                if arg == option
            ]

        self.assertEqual(values("-bios"), ["/proc/self/fd/19"])
        self.assertEqual(values("-netdev"), [
            f"tap,id=port2,fd={port2},vhost=off",
            f"tap,id=port3,fd={port3},vhost=off",
            f"tap,id=port4,fd={port4},vhost=off",
        ])
        nics = [dev for dev in values("-device") if "netdev=" in dev]
        self.assertEqual(nics, [
            "e1000,netdev=port2,romfile=,rombar=0",
            "e1000,netdev=port3,romfile=,rombar=0",
            "e1000,netdev=port4,romfile=,rombar=0",
        ])

        launch = self.launch.call_args.kwargs
        expected_fds = (19, port2, port3, port4)
        self.assertEqual(launch["pass_fds"], expected_fds)
        self.assertIs(launch["close_fds"], True)
        self.assertEqual(launch["env"], {})
        self.assertEqual(launch["stdin"], subprocess.DEVNULL)
        self.assertEqual(launch["stdout"], subprocess.PIPE)
        self.assertEqual(launch["stderr"], subprocess.DEVNULL)
        self.assertEqual(launch["bufsize"], 0)


class WiringTests(WorkerFixture):
    def setUp(self):
        super().setUp()
        replace = self.stack.enter_context

        # Disconnected network, three network/TAP pairs and BIOS.
        self.handles = [10, 11, 12, 13, 14, 15, 16, 19]
        handles = iter(self.handles)
        self.closed = []

        def allocate(stack, *args):
            fd = next(handles)
            stack.callback(self.closed.append, fd)
            return fd

        for name in ("new_network", "new_tap", "sealed_firmware"):
            replace(patch.object(worker, name, allocate))

        system = replace(patch.object(worker, "os"))
        system.fstat.side_effect = lambda fd: Mock(st_ino=fd)
        system.stat.side_effect = lambda path: system.fstat(
            system.setns.call_args.args[0]
        )
        owners = {12: 11, 14: 13, 16: 15}
        replace(patch.object(worker, "tap_namespace", owners.get))

        self.inspected = []
        self.changes = []

        def query(*args):
            network = system.setns.call_args.args[0]
            if "add" in args or "set" in args:
                self.assertEqual(self.inspected, [11, 13, 15, 10])
                self.drop.assert_not_called()
                self.changes.append((network, args))
                return
            if args != ("address", "show"):
                return []
            self.inspected.append(network)
            links = [{"ifname": "lo", "flags": ["LOOPBACK"]}]
            if network != 10:
                links.append({"ifname": "tap0", "flags": []})
            return links

        replace(patch.object(worker, "ip", query))

    def test_applied_goal_gets_a_workstation_on_port_three(self):
        self.source.buffer = io.BytesIO(b"continue\nboot\n")

        def launch(*args, **options):
            self.assertEqual(worker.os.setns.call_args.args[0], 13)
            self.drop.assert_called_once()
            return self.launch.return_value

        self.launch.side_effect = launch
        with patch.object(worker, "wait_for_chr"):
            worker.run(MARKER, "", "applied")

        self.launch.assert_called_once()
        self.assertEqual(self.changes, [
            (13, ("address", "add", "10.10.90.10/24", "dev", "tap0")),
            (13, ("link", "set", "tap0", "up")),
            (13, (
                "route", "add", "10.10.99.0/24", "via", "10.10.90.1",
            )),
        ])

    def test_identification_keeps_the_disconnected_network(self):
        self.source.buffer = io.BytesIO(b"continue\n")

        worker.run(MARKER, "", "identified")

        self.assertFalse(self.changes)
        self.assertEqual(worker.os.setns.call_args.args[0], 10)

    def test_creation_eof_releases_handles_without_booting(self):
        self.source.buffer = io.BytesIO()

        code = worker.run(MARKER, "")

        self.assertEqual(code, 0)
        self.assertEqual(self.output.getvalue(), "creating\nclosed\n")
        self.assertEqual(self.closed, [12, 11, 10])
        self.drop.assert_not_called()
        self.launch.assert_not_called()

    def test_verified_eof_releases_all_handles_without_booting(self):
        self.source.buffer = io.BytesIO(b"continue\n")

        code = worker.run(MARKER, "")

        self.assertEqual(code, 0)
        expected = "creating\nverified\nclosed\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.assertCountEqual(self.closed, self.handles)
        self.launch.assert_not_called()

    def reject_boot(self, reply):
        self.source.buffer = io.BytesIO(b"continue\n" + reply)

        with self.assertRaises(ValueError):
            worker.run(MARKER, "")
        expected = "creating\nverified\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.launch.assert_not_called()
        self.assertCountEqual(self.closed, self.handles)

    def test_partial_boot_at_eof_is_invalid(self):
        self.reject_boot(b"boot")

    def test_malformed_boot_is_invalid(self):
        self.reject_boot(b"boot!\n")

    def test_all_networks_inspected_before_boot(self):
        def reply(limit):
            self.launch.assert_not_called()
            if self.output.getvalue() == "creating\n":
                return b"continue\n"
            expected = "creating\nverified\n"
            self.assertEqual(self.output.getvalue(), expected)
            self.assertEqual(self.inspected, [11, 13, 15, 10])
            self.drop.assert_called_once()
            return b"boot\n"

        self.source.buffer.readline.side_effect = reply
        code = worker.run(MARKER, "")

        self.assertEqual(code, 0)
        self.assertEqual(self.source.buffer.readline.call_count, 2)
        self.assert_guest_launch(port2=12, port3=14, port4=16)
        self.assertCountEqual(self.closed, self.handles)


class ProtocolTests(WorkerFixture):
    def setUp(self):
        super().setUp()
        replace = self.stack.enter_context
        self.source.buffer.readline.return_value = b"boot\n"
        self.wire = replace(patch.object(worker, "wire"))
        self.bios = replace(patch.object(worker, "sealed_firmware"))

    def test_chr_launch_exposes_only_fixed_devices_and_taps(self):
        self.wire.return_value = [11, 12, 13]
        with patch.object(worker, "wait_for_chr") as wait:
            code = worker.run(MARKER, "", "chr")

        self.assertEqual(code, 0)
        self.drop.assert_called_once()
        self.bios.assert_not_called()
        self.wait.assert_not_called()
        wait.assert_called_once_with(self.launch.return_value)
        self.launch.assert_called_once_with(
            [
                "/usr/bin/qemu-system-x86_64",
                "-no-user-config",
                "-nodefaults",
                "-no-reboot",
                "-machine", "pc,accel=kvm",
                "-bios", "/bios.bin",
                "-display", "none",
                "-serial", "stdio",
                "-monitor", "none",
                "-parallel", "none",
                "-m", "512",
                "-drive", "format=raw,if=ide,file=/disk.raw",
                "-netdev", "tap,id=port2,fd=11,vhost=off",
                "-device", "e1000,netdev=port2,romfile=,rombar=0",
                "-netdev", "tap,id=port3,fd=12,vhost=off",
                "-device", "e1000,netdev=port3,romfile=,rombar=0",
                "-netdev", "tap,id=port4,fd=13,vhost=off",
                "-device", "e1000,netdev=port4,romfile=,rombar=0",
            ],
            env={},
            close_fds=True,
            pass_fds=(11, 12, 13),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )

    def test_bad_chr_request_fails_before_wiring(self):
        for fault, mode in (
            ("swap", "chr"),
            ("extra-link", "chr"),
            ("swap", "authenticated"),
            ("extra-link", "identified"),
            ("", "console failed"),
            ("", "/other.img"),
        ):
            with self.assertRaises(ValueError):
                worker.run(MARKER, fault, mode)
        self.wire.assert_not_called()
        self.launch.assert_not_called()

    def test_only_confirmed_faults_can_be_reported(self):
        self.wire.side_effect = worker.Refused("swap")

        with self.assertRaises(ValueError):
            worker.run(MARKER, "extra-link")
        self.assertEqual(self.output.getvalue(), "")

        code = worker.run(MARKER, "swap")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.output.getvalue(), "refused swap\n")
        self.pipes.assert_called()
        self.drop.assert_not_called()
        self.launch.assert_not_called()

    def test_privilege_failure_never_reports_verified(self):
        self.drop.side_effect = PermissionError

        with self.assertRaises(PermissionError):
            worker.run(MARKER, "")
        self.assertEqual(self.output.getvalue(), "")
        self.launch.assert_not_called()

    def test_only_bios_and_three_taps_survive_exec(self):
        guest = self.launch.return_value
        self.wire.return_value = [11, 12, 13]
        self.bios.return_value = 19

        def check_reaped():
            guest.terminate.assert_called_once()
            guest.wait.assert_called_once()
            self.assertNotIn("closed", self.output.getvalue())

        self.pipes.side_effect = check_reaped
        code = worker.run(MARKER, "")

        self.assertEqual(code, 0)
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.wait.assert_called_once_with(guest, MARKER)
        self.pipes.assert_called_once()

        self.assert_guest_launch(port2=11, port3=12, port4=13)

    def test_bad_exit_after_ready_never_reports_closed(self):
        release = Mock()

        def wire(stack, fault, mode):
            stack.callback(release)
            return [11, 12, 13]

        self.wire.side_effect = wire
        self.bios.return_value = 19
        self.wait.side_effect = lambda guest, marker: print("ready")
        for status in (-11, 7):
            with self.subTest(status=status):
                guest = Mock()
                guest.poll.return_value = None
                guest.wait.return_value = status
                self.launch.return_value = guest
                release.reset_mock()

                with redirect_stdout(io.StringIO()) as events:
                    with self.assertRaises(ValueError) as error:
                        worker.run(MARKER, "")
                self.assertIn(str(status), str(error.exception))
                expected = "verified\nready\n"
                self.assertEqual(events.getvalue(), expected)
                guest.stdout.close.assert_called_once()
                release.assert_called_once()


class ChrFixture(WorkerFixture):
    def setUp(self):
        super().setUp()
        replace = self.stack.enter_context
        replace(patch.object(worker, "wire", return_value=[4, 5, 6]))
        self.source.buffer.readline.return_value = b"boot\n"
        self.source.buffer.read.return_value = b""
        self.guest = self.launch.return_value
        self.serial = self.guest.stdout
        self.select = replace(patch.object(worker.select, "select"))

    def console(self, chunks, *after):
        self.serial.read.side_effect = chunks
        events = [[self.serial] for _ in chunks] + list(after)

        def available(readers, writers, errors, timeout=None):
            self.assertCountEqual(readers, [self.source, self.serial])
            # Let the worker check an idle console before the next
            # blocking wait receives the shutdown request.
            if not events:
                if timeout == 0:
                    return [], [], []
                return [self.source], [], []
            event = events.pop(0)
            if not event:
                self.assertEqual(timeout, 0)
            return event, [], []

        self.select.side_effect = available


class WorkerDialogueTests(ChrFixture):
    BANNER = b"private\x1bc" + CHR_PROMPT
    SERIAL_EOF = "CHR serial output closed."

    def check_serial_failure(self, script, expected):
        script.control = self.source
        script.pending = self.BANNER
        self.select.side_effect = script.select
        guest = script.guest
        guest.wait.return_value = 0
        self.launch.return_value = guest

        with redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(ValueError) as error:
                worker.run(MARKER, "", "authenticated")
        self.assertEqual(str(error.exception), expected)
        self.assertEqual(self.output.getvalue(), "verified\n")
        self.assertEqual(errors.getvalue(), "")
        self.assertEqual(len(script.steps), 0)
        guest.stdin.close.assert_called_once()
        guest.stdout.close.assert_called_once()
        guest.terminate.assert_called_once()
        guest.wait.assert_called_once()

    def test_serial_eof_after_wrong_marker_blocks_confirmation(self):
        steps = test_chr_console.login(b"fedcba9876543210")
        script = test_chr_console.Dialogue(steps, trailing_read=b"")

        self.check_serial_failure(script, self.SERIAL_EOF)

    def test_wrong_marker_then_overflow_blocks_confirmation(self):
        steps = test_chr_console.login(b"fedcba9876543210")
        script = test_chr_console.Dialogue(steps, trailing_read=b"x")
        reply_bytes = sum(len(reply) for _, reply in steps)
        limit_bytes = len(self.BANNER) + reply_bytes

        with patch.object(worker, "SERIAL_LIMIT_BYTES", limit_bytes):
            self.check_serial_failure(
                script, "CHR serial output limit exceeded."
            )

    def test_serial_eof_during_login_reaps_without_confirmation(self):
        request, _ = test_chr_console.login()[0]
        script = test_chr_console.Dialogue([(request, b"")])

        self.check_serial_failure(script, self.SERIAL_EOF)


class ChrTests(ChrFixture):
    def test_exact_split_prompt_without_newline_then_shutdown(self):
        chunks = [b"booting\r\n"]
        chunks.extend(bytes([byte]) for byte in CHR_PROMPT)
        self.console(chunks)

        code = worker.run(MARKER, "", "chr")

        self.assertEqual(code, 0)
        expected = "verified\nready\nclosed\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.guest.terminate.assert_called_once()
        self.guest.wait.assert_called_once()

    def test_terminal_reset_starts_a_line_even_across_reads(self):
        self.console([b"H\x1b[J\x1b", b"c", CHR_PROMPT])

        worker.wait_for_chr(self.guest)

        self.assertEqual(self.output.getvalue(), "ready\n")

    def test_control_eof_precedes_even_a_complete_prompt(self):
        self.console([CHR_PROMPT], [self.source])

        code = worker.run(MARKER, "", "chr")

        self.assertEqual(code, 0)
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.serial.close.assert_called_once()
        self.guest.terminate.assert_called_once()
        self.guest.wait.assert_called_once()
        self.pipes.assert_called_once()

    def test_control_eof_during_a_partial_prompt_stops_guest(self):
        self.console([CHR_PROMPT[:-1]])

        code = worker.run(MARKER, "", "chr")

        self.assertEqual(code, 0)
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.guest.wait.assert_called_once()

    def test_cancellation_wins_over_pending_serial_data(self):
        self.console([], [self.source, self.serial])

        worker.wait_for_chr(self.guest)

        self.serial.read.assert_not_called()
        self.assertEqual(self.output.getvalue(), "")

    def test_extra_control_data_is_never_guest_input(self):
        self.console([], [self.source])
        self.source.buffer.read.return_value = b"x"

        with self.assertRaisesRegex(ValueError, "control"):
            worker.wait_for_chr(self.guest)
        self.assertEqual(self.output.getvalue(), "")

    def test_wrong_or_stale_prompts_never_report_ready(self):
        version = CHR_PROMPT.split()[1]
        longer_version_prompt = CHR_PROMPT.replace(
            version, version + b"0"
        )

        for chunks in (
            [b"Login: "],
            [b"CHR Login: "],
            [b"prefix " + CHR_PROMPT],
            [b"H\x1b[Jc" + CHR_PROMPT],
            [b"H\x1b[J\x1bC" + CHR_PROMPT],
            [b"\x1bcx" + CHR_PROMPT],
            [longer_version_prompt],
            [CHR_PROMPT.replace(b"CHR", b"MikroTik")],
            [CHR_PROMPT.replace(b"\r\r", b"\r")],
            [CHR_PROMPT[:-1]],
            [CHR_PROMPT + b"extra"],
            [CHR_PROMPT, b"extra"],
        ):
            with self.subTest(chunks=chunks):
                self.console(chunks)
                worker.wait_for_chr(self.guest)
                self.assertEqual(self.output.getvalue(), "")

    def test_serial_eof_before_ready_fails_without_transcript(self):
        self.console([b"private\n" + CHR_PROMPT, b""])

        with self.assertRaises(ValueError) as error:
            worker.wait_for_chr(self.guest)
        self.assertNotIn("private", str(error.exception))
        self.assertNotIn("MikroTik", str(error.exception))
        self.assertEqual(self.output.getvalue(), "")

    def test_guest_must_still_be_alive_after_prompt(self):
        self.console([CHR_PROMPT])
        self.guest.poll.side_effect = [None, 0]

        with self.assertRaises(ValueError):
            worker.wait_for_chr(self.guest)
        self.assertEqual(self.output.getvalue(), "")

    def test_after_ready_serial_is_drained_until_eof_fails(self):
        self.console(
            [CHR_PROMPT], [], [self.serial], [self.serial]
        )
        self.serial.read.side_effect = [CHR_PROMPT, CHR_PROMPT, b""]

        with self.assertRaisesRegex(ValueError, "serial"):
            worker.wait_for_chr(self.guest)
        self.assertEqual(self.output.getvalue(), "ready\n")

    def test_serial_flood_is_bounded_and_private(self):
        chunk_bytes = 4096
        limit_bytes = 64 * 1024
        chunks = [b"x" * chunk_bytes] * (limit_bytes // chunk_bytes)
        self.console(chunks + [b"x"])

        with self.assertRaisesRegex(ValueError, "limit") as error:
            worker.wait_for_chr(self.guest)
        self.assertNotIn("xxxx", str(error.exception))
        self.assertEqual(self.output.getvalue(), "")


class ConsoleTests(ChrFixture):
    EXPECTED_LIMIT_BYTES = 64 * 1024

    def setUp(self):
        super().setUp()
        self.addresses = chr_interfaces.addresses(MARKER)
        self.verify = self.stack.enter_context(
            patch.object(chr_console, "verify")
        )
        self.verify.return_value = ("identified", SPARE_BYTES)

    def assert_disposed(self):
        self.guest.stdin.close.assert_called_once()
        self.serial.close.assert_called_once()
        self.guest.terminate.assert_called_once()
        self.guest.wait.assert_called_once()
        self.pipes.assert_called_once()

    def test_authentication_gets_remaining_bytes_after_prompt(self):
        banner = b"private\x1bc" + CHR_PROMPT
        self.console([banner[:-1], banner[-1:]])
        self.verify.return_value = ("authenticated", SPARE_BYTES)

        code = worker.run(MARKER, "", "authenticated")
        self.assertEqual(code, 0)
        expected = "verified\nauthenticated\nclosed\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.verify.assert_called_once_with(
            self.guest, MARKER, self.addresses, "authenticated",
            self.EXPECTED_LIMIT_BYTES - len(banner), None,
        )
        self.assertEqual(
            self.launch.call_args.kwargs["stdin"], subprocess.PIPE
        )
        self.assert_disposed()

    def test_only_three_of_nine_devices_have_verified_backends(self):
        self.console([CHR_PROMPT])

        code = worker.run(MARKER, "", "identified")
        self.assertEqual(code, 0)
        expected = "verified\nidentified\nclosed\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.verify.assert_called_once_with(
            self.guest, MARKER, self.addresses, "identified",
            self.EXPECTED_LIMIT_BYTES - len(CHR_PROMPT), None,
        )

        def device(role, port=None):
            mac = self.addresses[role]
            backend = "" if port is None else f",netdev=port{port}"
            return f"e1000{backend},mac={mac},romfile=,rombar=0"

        args = worker.qemu_arguments("/bios.bin", "stdio")
        args.extend([
            "-m", "512",
            "-drive", "format=raw,if=ide,file=/disk.raw",
            "-device", device("port_1_wan"),
            "-netdev", "tap,id=port2,fd=4,vhost=off",
            "-device", device("port_2_access_point", 2),
            "-netdev", "tap,id=port3,fd=5,vhost=off",
            "-device", device("port_3_personal_workstation", 3),
            "-netdev", "tap,id=port4,fd=6,vhost=off",
            "-device", device("port_4_proxmox_server", 4),
        ])
        wan_and_wired_ports = 4
        for role in chr_interfaces.ROLES[wan_and_wired_ports:]:
            args.extend(["-device", device(role)])

        self.launch.assert_called_once_with(
            args,
            env={},
            close_fds=True,
            pass_fds=(4, 5, 6),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        self.assert_disposed()

    def test_only_the_workstation_keeps_its_tap(self):
        from tools.lab.models import access

        ports = {"port_2_access_point": {}, worker.WORKSTATION: {}}
        pairs = [socket.socketpair(type=socket.SOCK_DGRAM)
                 for role in ports]
        peers = {local: remote.fileno() for local, remote in pairs}

        self.console([CHR_PROMPT])
        first = "traffic differs: 2 differences: café open (ping)"
        # Put the line limit inside the final port number.
        prefix = first + "; "
        visible = " blocked (tcp 500"
        padding = MAX_LINE - len(ascii(prefix)[1:-1]) - len(visible)
        reason = prefix + "x" * padding + visible + "05)"
        self.verify.return_value = (reason, SPARE_BYTES)
        with (
            patch.dict(access.PORTS, ports, clear=True),
            patch.object(socket, "socketpair", side_effect=pairs),
        ):
            worker.run(MARKER, "", "applied")

        args = self.launch.call_args.args[0]
        _, event, closed = self.output.getvalue().splitlines()
        self.assertTrue(console_failure("applied", event))
        self.assertEqual(event, ascii(first)[1:-1] + " ...")
        self.assertEqual(closed, "closed")
        wires = self.verify.call_args.args[-1]
        self.assertEqual(wires.keys(), ports.keys())
        direct = peers[wires["port_2_access_point"]]
        shared = peers[wires[worker.WORKSTATION]]
        # wire() is patched to return 4, 5 and 6 for ports 2 to 4.
        inherited = self.launch.call_args.kwargs["pass_fds"]
        self.assertCountEqual(inherited, [5, direct, shared])
        backends = [
            args[i + 1] for i, flag in enumerate(args)
            if flag == "-netdev"
        ]
        self.assertCountEqual(backends, [
            f"dgram,id=wire2,local.type=fd,local.str={direct}",
            "tap,id=port3,fd=5,vhost=off",
            f"dgram,id=wire3,local.type=fd,local.str={shared}",
            "hubport,id=tap,hubid=3,netdev=port3",
            "hubport,id=cable,hubid=3,netdev=wire3",
            "hubport,id=hub,hubid=3",
        ])
        for role, backend in (
            ("port_2_access_point", "wire2"),
            (worker.WORKSTATION, "hub"),
        ):
            mac = self.addresses[role]
            nic = f"e1000,netdev={backend},mac={mac},"
            self.assertTrue(any(arg.startswith(nic) for arg in args))
        for local, remote in pairs:
            self.assertEqual(local.fileno(), -1)
            self.assertEqual(remote.fileno(), -1)

    def test_stale_prompt_never_starts_dialogue(self):
        self.console([CHR_PROMPT, b"extra"])

        worker.run(MARKER, "", "identified")
        self.verify.assert_not_called()
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.assert_disposed()

    def test_missing_tap_role_stops_before_launch(self):
        self.console([])
        del self.addresses["port_3_personal_workstation"]

        with patch.object(
            chr_interfaces, "addresses", return_value=self.addresses
        ):
            with self.assertRaisesRegex(ValueError, "TAP role"):
                worker.run(MARKER, "", "identified")
        self.launch.assert_not_called()
        self.verify.assert_not_called()

    def test_control_eof_during_dialogue_stops_guest(self):
        self.console([CHR_PROMPT])
        self.verify.return_value = None

        worker.run(MARKER, "", "authenticated")
        self.verify.assert_called_once()
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.assert_disposed()

    def test_control_eof_wins_over_completed_proof(self):
        self.console([CHR_PROMPT], [], [self.source, self.serial])

        worker.run(MARKER, "", "identified")
        self.verify.assert_called_once()
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.assert_disposed()

    def test_rejection_reports_only_failure_then_disposal(self):
        self.console([CHR_PROMPT], [], [self.serial])
        self.serial.read.side_effect = [CHR_PROMPT, b"private"]
        self.verify.return_value = ("console failed", SPARE_BYTES)

        code = worker.run(MARKER, "", "identified")
        self.assertEqual(code, 0)
        expected = "verified\nconsole failed\nclosed\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.assertEqual(self.serial.read.call_count, 2)
        self.assert_disposed()

    def test_control_eof_wins_over_rejection(self):
        self.console([CHR_PROMPT], [], [self.source])
        self.verify.return_value = ("console failed", SPARE_BYTES)

        worker.run(MARKER, "", "identified")
        self.verify.assert_called_once()
        self.assertEqual(self.output.getvalue(), "verified\nclosed\n")
        self.assert_disposed()

    def test_rejection_with_bad_exit_never_confirms_disposal(self):
        self.console([CHR_PROMPT])
        self.verify.return_value = ("console failed", SPARE_BYTES)
        self.guest.wait.return_value = 7

        with self.assertRaisesRegex(ValueError, "exit status"):
            worker.run(MARKER, "", "identified")
        expected = "verified\nconsole failed\n"
        self.assertEqual(self.output.getvalue(), expected)

    def test_unexpected_error_is_never_a_rejected_proof(self):
        self.console([CHR_PROMPT])
        self.verify.side_effect = BrokenPipeError

        with self.assertRaises(BrokenPipeError):
            worker.run(MARKER, "", "authenticated")
        self.assertEqual(self.output.getvalue(), "verified\n")
        self.guest.stdin.close.assert_called_once()
        self.guest.wait.assert_called_once()

    def test_input_close_error_reaps_without_confirmation(self):
        self.console([CHR_PROMPT])
        self.guest.stdin.close.side_effect = OSError

        with self.assertRaises(OSError):
            worker.run(MARKER, "", "identified")
        expected = "verified\nidentified\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.serial.close.assert_called_once()
        self.guest.wait.assert_called_once()

    def test_guest_must_still_be_alive_after_dialogue(self):
        self.console([CHR_PROMPT])

        def proof(*args):
            self.guest.poll.return_value = 0
            return "authenticated", SPARE_BYTES

        self.verify.side_effect = proof

        with self.assertRaisesRegex(ValueError, "before shutdown"):
            worker.run(MARKER, "", "authenticated")
        self.assertEqual(self.output.getvalue(), "verified\n")
        self.guest.stdin.close.assert_called_once()

    def test_drain_keeps_dialogue_budget_and_never_repeats_goal(self):
        self.console(
            [CHR_PROMPT], [], [], [self.serial], [self.serial]
        )
        self.serial.read.side_effect = [CHR_PROMPT, CHR_PROMPT, b"x"]
        self.verify.return_value = ("identified", len(CHR_PROMPT))

        with self.assertRaisesRegex(ValueError, "limit"):
            worker.run(MARKER, "", "identified")
        expected = "verified\nidentified\n"
        self.assertEqual(self.output.getvalue(), expected)
        self.verify.assert_called_once()
        self.guest.stdin.close.assert_called_once()
        self.guest.wait.assert_called_once()


class ShutdownTests(TestCase):
    def test_exit_before_stop_always_fails(self):
        for status in (0, -signal.SIGTERM, -11, 7):
            with self.subTest(status=status):
                guest = Mock()
                guest.poll.return_value = status
                guest.wait.return_value = status

                with self.assertRaisesRegex(ValueError, "before"):
                    worker.stop(guest)
                guest.terminate.assert_not_called()
                guest.stdout.close.assert_called_once()

    def test_requested_termination_accepts_both_clean_outcomes(self):
        for status in (0, -signal.SIGTERM):
            with self.subTest(status=status):
                guest = Mock()
                guest.poll.return_value = None
                guest.wait.return_value = status

                worker.stop(guest)
                guest.terminate.assert_called_once()
                guest.wait.assert_called_once_with(
                    timeout=worker.CHILD_TIMEOUT_SECONDS
                )
                guest.kill.assert_not_called()

    def test_forced_shutdown_fails_even_if_reaped_cleanly(self):
        guest = Mock()
        guest.poll.return_value = None
        timeout = worker.CHILD_TIMEOUT_SECONDS
        guest.wait.side_effect = [
            subprocess.TimeoutExpired("guest", timeout),
            0,
        ]

        with self.assertRaisesRegex(ValueError, "forced"):
            worker.stop(guest)
        guest.kill.assert_called_once()
        self.assertEqual(guest.wait.call_count, 2)
        guest.wait.assert_called_with(timeout=timeout)
        guest.stdout.close.assert_called_once()


class MarkerTests(TestCase):
    def test_already_buffered_extra_output_prevents_ready(self):
        guest = Mock()
        guest.stdout = io.BytesIO(MARKER.encode() + b"\nextra")
        guest.poll.return_value = None
        pending = ([guest.stdout], [], [])

        with patch.object(
            worker.select, "select", return_value=pending
        ):
            with redirect_stdout(io.StringIO()) as events:
                with self.assertRaises(ValueError):
                    worker.wait_for_shutdown(guest, MARKER)
        self.assertEqual(events.getvalue(), "")

    def test_live_marker_then_control_eof(self):
        guest = Mock()
        guest.stdout = io.BytesIO(MARKER.encode() + b"\n")
        guest.poll.return_value = None
        control = Mock()
        control.buffer = io.BytesIO()
        polls = [([], [], []), ([control], [], [])]

        with patch.object(worker.select, "select", side_effect=polls):
            with patch.object(worker.sys, "stdin", control):
                with redirect_stdout(io.StringIO()) as events:
                    worker.wait_for_shutdown(guest, MARKER)
        self.assertEqual(events.getvalue(), "ready\n")
