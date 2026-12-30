import io
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, mock_open, patch

from tools.lab.adapters import chr_console, open_tofu, traffic
from tools.lab.models.chr_interfaces import ROLES, addresses


GUEST_CERTIFICATE = (
    "-----BEGIN CERTIFICATE-----\n"
    "Z3Vlc3Q=\n"
    "-----END CERTIFICATE-----\n"
)
MARKER = "0123456789abcdef"
SHELL_PROMPT = b"\r\r\r\x1b[9999B[admin@CHR] > "
PROOF = b':put ("01234567" . "89abcdef")'
INVENTORY = (
    b':foreach i in=[/interface/ethernet/find] do={'
    b':local p [/interface/ethernet/get $i];'
    b':put ( ($p->"name") . "," . ($p->"default-name") . "," . '
    b'($p->"mac-address") . "," . ($p->"orig-mac-address"))}'
)
CLIENT_COUNT = b":put [:len [/ip/dhcp-client/find]]"
CLIENT_INTERFACE = b":put [/ip/dhcp-client/get [find] interface]"


def command(text, result):
    reply = text + b"\r\n\r" + result + b"\r\n" + SHELL_PROMPT
    return text + b"\r", reply


def login(result=MARKER.encode()):
    return [
        (b"admin+ct250w\r", b"admin+ct250w\r\nPassword: "),
        (
            b"\r",
            b"welcome\r\nDo you want to see the software "
            b"license? [Y/n]: ",
        ),
        (
            b"n",
            b"metadata\r\nChange your password (Ctrl-C to skip)"
            b"\r\n\r\r\r\x1b[9999Bnew password> ",
        ),
        (b"\x03", b"\rnew password> \r\n\r" + SHELL_PROMPT),
        command(PROOF, result),
    ]


def inventory(*, wan=1):
    wan_role_index = 1
    role_indices = [4, 2, 3, 7, 5, 8, 6, 9]
    role_indices.insert(wan - 1, wan_role_index)

    rows = []
    for ether_index, role_index in enumerate(role_indices, start=1):
        mac = f"02:01:23:45:67:0{role_index}"
        name = f"ether{ether_index}"
        rows.append(f"{name},{name},{mac},{mac}")
    return "\r\n".join(reversed(rows)).encode()


def inventory_commands(
    *, rows=None, count=b"1", dhcp_interface=b"ether1"
):
    if rows is None:
        rows = inventory()
    return [
        command(INVENTORY, rows),
        command(CLIENT_COUNT, count),
        command(CLIENT_INTERFACE, dhcp_interface),
    ]


def identification(**replies):
    return login() + inventory_commands(**replies)


class Dialogue:
    """Release each reply only after its exact request."""

    def __init__(self, steps, *, trailing_read=None):
        self.steps = list(steps)
        self.pending = b""
        self.fragment = None
        self.control = Mock()
        self.control.buffer = io.BytesIO()
        self.cancel = False
        self.trailing_read = trailing_read
        self.guest = Mock()
        self.guest.poll.return_value = None
        self.guest.stdin.write.side_effect = self.write
        self.guest.stdout.read.side_effect = self.read

    def write(self, request):
        expected, self.pending = self.steps.pop(0)
        if request != expected:
            raise AssertionError("Unexpected console input.")
        return len(request)

    def read(self, size):
        if not self.steps and not self.pending:
            if self.trailing_read is not None:
                self.pending = self.trailing_read
                self.trailing_read = None
        count = min(self.fragment or size, size)
        data = self.pending[:count]
        self.pending = self.pending[count:]
        return data

    def select(self, readers, writers, errors, timeout=None):
        if set(readers) != {self.control, self.guest.stdout}:
            raise AssertionError("Missing control or console.")
        ready = []
        if self.cancel:
            ready.append(self.control)
        trailing = not self.steps and self.trailing_read is not None
        if self.pending or trailing or timeout is None:
            ready.append(self.guest.stdout)
        return ready, [], []

    def verify(
        self, goal="authenticated", remaining_bytes=64 * 1024,
        marker=MARKER,
    ):
        with (
            patch.object(sys, "stdin", self.control),
            patch.object(chr_console.select, "select", self.select),
        ):
            return chr_console.verify(
                self.guest, marker, addresses(marker), goal,
                remaining_bytes,
            )


class ConsoleTests(TestCase):
    def assert_refused(self, steps, goal="authenticated"):
        output = io.StringIO()

        with redirect_stdout(output), redirect_stderr(output):
            event, _ = Dialogue(steps).verify(goal)
        self.assertEqual(event, "console failed")
        self.assertEqual(output.getvalue(), "")

    def test_refusal_is_distinct_from_transport_errors(self):
        refusal = chr_console.ProofRefused

        self.assertFalse(issubclass(refusal, ValueError))

    def test_invalid_goal_or_stale_assignment_prevents_input(self):
        guest = Mock()
        assigned = addresses(MARKER)
        other = addresses("fedcba9876543210")
        remaining_bytes = 1024

        for goal, nics in (
            ("ready", assigned),
            ("identified", other),
        ):
            with self.assertRaises(ValueError):
                chr_console.verify(
                    guest, MARKER, nics, goal, remaining_bytes
                )
        self.assertFalse(guest.stdin.write.called)

    def test_fragmented_login_stops_after_distinct_proof(self):
        steps = login()
        dialogue = Dialogue(steps)
        dialogue.fragment = 1
        reply_bytes = sum(len(reply) for _, reply in steps)

        outcome = dialogue.verify(remaining_bytes=reply_bytes)
        self.assertEqual(outcome, ("authenticated", 0))
        self.assertFalse(dialogue.steps)
        self.assertFalse(MARKER.encode() in PROOF)

    def test_challenge_changes_with_the_run(self):
        steps = login()
        second = "fedcba9876543210"
        proof = b':put ("fedcba98" . "76543210")'
        steps[-1] = command(proof, second.encode())
        reply_bytes = sum(len(reply) for _, reply in steps)

        outcome = Dialogue(steps).verify(
            marker=second, remaining_bytes=reply_bytes
        )
        self.assertEqual(outcome, ("authenticated", 0))

        steps[-1] = command(proof, MARKER.encode())

        outcome = Dialogue(steps).verify(
            marker=second, remaining_bytes=reply_bytes
        )
        self.assertEqual(outcome, ("console failed", 0))

    def test_wrong_challenge_stops_before_inventory(self):
        commands = inventory_commands()
        dialogue = Dialogue(login(b"fedcba9876543210") + commands)

        event, _ = dialogue.verify("identified")
        self.assertEqual(event, "console failed")
        self.assertEqual(dialogue.steps, commands)

    def test_dhcp_client_follows_wan_to_ether4(self):
        rows = inventory(wan=4)
        steps = identification(rows=rows, dhcp_interface=b"ether4")

        event, _ = Dialogue(steps).verify("identified")
        self.assertEqual(event, "identified")

        steps = identification(rows=rows, dhcp_interface=b"ether1")

        self.assert_refused(steps, "identified")

    def test_identification_uses_one_budget_and_no_output(self):
        steps = identification()
        reply_bytes = sum(len(reply) for _, reply in steps)
        spare_bytes = 17
        allowance_bytes = reply_bytes + spare_bytes
        dialogue = Dialogue(steps)
        output = io.StringIO()

        with redirect_stdout(output), redirect_stderr(output):
            outcome = dialogue.verify("identified", allowance_bytes)
        self.assertEqual(outcome, ("identified", spare_bytes))
        self.assertFalse(dialogue.steps)
        self.assertFalse(output.getvalue())

        with self.assertRaisesRegex(ValueError, "limit"):
            Dialogue(steps).verify("identified", reply_bytes - 1)

    def test_exhausted_budget_prevents_input(self):
        for remaining_bytes in (0, -1):
            dialogue = Dialogue(login())

            with self.assertRaisesRegex(ValueError, "limit"):
                dialogue.verify(remaining_bytes=remaining_bytes)
            self.assertFalse(dialogue.guest.stdin.write.called)

    def test_incomplete_prompt_ends_in_serial_eof(self):
        steps = login()

        for index, (request, reply) in enumerate(steps):
            with self.subTest(step=index):
                partial = steps[:index] + [(request, reply[:-1])]

                with self.assertRaisesRegex(ValueError, "closed"):
                    Dialogue(partial).verify()

    def test_wrong_prompt_never_sends_next_input(self):
        steps = login()

        for index in range(len(steps) - 1):
            with self.subTest(step=index):
                request, reply = steps[index]

                for wrong in (
                    reply + b"x",
                    SHELL_PROMPT,
                    SHELL_PROMPT + reply,
                ):
                    invalid = steps[:index] + [(request, wrong)]

                    self.assert_refused(invalid)

        request, reply = steps[0]

        self.assert_refused([(request, b"private" + reply)])

    def test_echo_or_stale_result_cannot_prove_login(self):
        steps = login()
        request, reply = steps.pop()
        marker = MARKER.encode()

        for invalid in (
            request + b"\n\r" + SHELL_PROMPT,
            marker + b"\r\n" + SHELL_PROMPT,
            reply.replace(marker, b"fedcba9876543210"),
            reply.replace(marker, marker + b" "),
            reply.replace(marker, marker + b"\r\n" + marker),
            b"private" + reply,
            reply + b"x",
        ):
            self.assert_refused(steps + [(request, invalid)])

    def test_bad_inventory_or_dhcp_cannot_prove_identity(self):
        rows = inventory()
        invalid = {
            "missing row": dict(rows=rows.split(b"\r\n", 1)[1]),
            "extra field": dict(rows=rows + b",extra"),
            "modified MAC": dict(rows=rows.replace(b"07", b"08", 1)),
            "duplicate MAC": dict(rows=rows.replace(b"07", b"08")),
            "unknown MAC": dict(rows=rows.replace(b"07", b"10")),
            "unknown factory name": dict(
                rows=rows.replace(b"ether1", b"wan")
            ),
            "non-ASCII row": dict(rows=rows + b"\xff"),
            "missing DHCP client": dict(count=b"0"),
            "multiple DHCP clients": dict(count=b"2"),
            "DHCP outside WAN": dict(dhcp_interface=b"ether2"),
            "repeated DHCP interface": dict(
                dhcp_interface=b"ether1\r\nether1"
            ),
        }

        for fault, replies in invalid.items():
            with self.subTest(fault=fault):
                steps = identification(**replies)

                self.assert_refused(steps, "identified")

    def test_control_eof_precedes_even_pending_output(self):
        dialogue = Dialogue(login())
        dialogue.pending = b"private"
        dialogue.cancel = True

        self.assertIsNone(dialogue.verify())
        dialogue.guest.stdout.read.assert_not_called()
        self.assertFalse(dialogue.guest.stdin.write.called)

    def test_control_data_is_never_forwarded(self):
        dialogue = Dialogue(login())
        dialogue.cancel = True
        dialogue.control.buffer = io.BytesIO(b"x")

        with self.assertRaisesRegex(ValueError, "control"):
            dialogue.verify()
        self.assertFalse(dialogue.guest.stdin.write.called)

    def test_cancellation_during_partial_reply_stops_reads(self):
        dialogue = Dialogue(login())

        def partial(size):
            dialogue.cancel = True
            return dialogue.read(1)

        dialogue.guest.stdout.read.side_effect = partial

        self.assertIsNone(dialogue.verify())
        dialogue.guest.stdout.read.assert_called_once()
        self.assertEqual(dialogue.guest.stdin.write.call_count, 1)

    def test_queued_data_after_prompt_refuses_proof(self):
        steps = login()
        reply_bytes = sum(len(reply) for _, reply in steps)
        request, reply = steps.pop()
        steps.append((request, reply + b"x"))
        dialogue = Dialogue(steps)
        dialogue.fragment = len(reply)

        outcome = dialogue.verify(remaining_bytes=reply_bytes + 1)
        self.assertEqual(outcome, ("console failed", 0))

        dialogue = Dialogue(steps)
        dialogue.fragment = len(reply)

        with self.assertRaisesRegex(ValueError, "limit"):
            dialogue.verify(remaining_bytes=reply_bytes)

    def test_serial_eof_after_prompt_is_a_transport_error(self):
        dialogue = Dialogue(login(), trailing_read=b"")

        with self.assertRaisesRegex(ValueError, "closed"):
            dialogue.verify()

    def test_cancel_at_proof_boundary_prevents_success(self):
        dialogue = Dialogue(login())

        def read(size):
            data = dialogue.read(size)
            if not dialogue.steps:
                dialogue.cancel = True
            return data

        dialogue.guest.stdout.read.side_effect = read

        self.assertIsNone(dialogue.verify())
        self.assertFalse(dialogue.steps)

    def test_requires_live_guest_and_complete_writes(self):
        dialogue = Dialogue(login())
        dialogue.guest.poll.return_value = 0

        with self.assertRaises(ValueError):
            dialogue.verify()
        self.assertFalse(dialogue.guest.stdin.write.called)

        dialogue = Dialogue(login())
        dialogue.guest.stdin.write.side_effect = lambda data: 1

        with self.assertRaises(ValueError):
            dialogue.verify()
        dialogue.guest.stdout.read.assert_not_called()

    def test_apply_follows_observed_port_and_silent_setup(self):
        steps = identification()
        # The test inventory puts the workstation on ether4.
        shuffled_ports = (
            "ether1",
            "ether3",
            "ether4",
            "ether2",
            "ether6",
            "ether8",
            "ether5",
            "ether7",
            "ether9",
        )
        factory_names = dict(zip(ROLES, shuffled_ports))
        bridge = "02:01:23:45:67:F0"
        hardware = {
            "factory_names": factory_names,
            "bridge_mac": bridge,
        }
        router_password = bytes(range(16))
        admin_password = bytes(reversed(range(16)))
        path = Path(
            "infrastructure/network/sites/home/open-tofu/"
            "router-os/first-run/console.rsc"
        )
        script = path.read_text()
        filled = script.replace("<port 3 factory name>", "ether4")
        filled = filled.replace("<bridge MAC>", bridge)
        filled = filled.replace(
            "<admin password>", admin_password.hex()
        )
        filled = filled.replace(
            "<opentofu password>", router_password.hex()
        )
        for line in filled.splitlines():
            if not line or line.startswith("#"):
                continue
            self.assertFalse("<" in line, "Unresolved placeholder.")
            text = line.encode()
            reply = text + b"\r\n\r" + SHELL_PROMPT
            steps.append((text + b"\r", reply))

        read = b":put [/file/get api.crt contents]"
        pem = GUEST_CERTIFICATE
        printed = pem.encode().replace(b"\n", b"\r\n")
        steps.append(command(read, printed))

        wait = (
            b":while ([:len [/ip/firewall/filter/find invalid]]>0) "
            b"do={:delay 100ms}; :delay 2s"
        )
        steps.append((wait + b"\r", wait + b"\r\n\r" + SHELL_PROMPT))
        steps.append(command(
            chr_console.FILTER_RULES,
            b"tcp|!80,90-92|10.0.0.5|10.0.1.0/24|\r\n||||"
        ))
        steps.append(command(
            chr_console.NAT_RULES,
            b"udp|7000||10.0.1.32/28|10.0.1.7\r\n"
            b"|||10.0.1.10-10.0.1.20|"
        ))

        for request, table in zip(steps[-2:], (b"filter", b"nat")):
            self.assertTrue(b"/" + table + b"/" in request[0])
            self.assertTrue(request[0].endswith(b':put "||||"\r'))

        # Wrapping changes the echo and invalidates the reply.
        width = int(re.search(rb"(\d+)w", chr_console.LOGIN_NAME)[1])
        longest = max(
            len(request.removesuffix(b"\r")) for request, _ in steps
        )
        self.assertLessEqual(longest, width - len(b"[admin@CHR] > "))

        dialogue = Dialogue(steps)
        with (
            patch("builtins.open", mock_open(read_data=script)),
            patch.object(
                chr_console.os, "urandom",
                side_effect=[router_password, admin_password],
            ),
            patch.object(open_tofu, "apply") as apply,
            patch.object(traffic, "verify", return_value="") as check,
        ):
            apply.side_effect = (
                lambda hardware, password, pem, wait: wait()
            )
            event, _ = dialogue.verify("applied")

        self.assertEqual(event, "applied")
        self.assertEqual(len(dialogue.steps), 0)
        check.assert_called_once()
        ranges, hosts = check.call_args.args[-2:]
        self.assertEqual(ranges, [
            ("tcp", 80, 80),
            ("tcp", 90, 92),
            ("udp", 7000, 7000),
        ])
        self.assertEqual(hosts, {
            "10.0.0.5", "10.0.1.7", "10.0.1.10", "10.0.1.20",
            "10.0.1.32", "10.0.1.47",
        })
        self.assertEqual(apply.call_count, 1)
        expected = (hardware, router_password.hex(), pem)
        self.assertEqual(apply.call_args.args[:-1], expected)

    def test_only_one_public_certificate_can_reach_open_tofu(self):
        read = b":put [/file/get api.crt contents]"
        pem = GUEST_CERTIFICATE.encode()

        with (
            patch("builtins.open", mock_open(read_data="")),
            patch.object(open_tofu, "apply") as apply,
        ):
            for invalid in (
                b"",
                pem + pem,
                pem + b"-----BEGIN PRIVATE KEY-----",
                b"extra" + pem,
            ):
                steps = identification() + [command(read, invalid)]
                self.assert_refused(steps, "applied")
            apply.assert_not_called()

    def test_console_log_keeps_the_failure_reason(self):
        read = b":put [/file/get api.crt contents]"
        pem = GUEST_CERTIFICATE.encode()
        steps = identification() + [command(read, pem)]

        with (
            patch("builtins.open", mock_open(read_data="")),
            patch.object(open_tofu, "apply") as apply,
            patch.object(traffic, "verify") as check,
        ):
            for result, detail, expected in (
                ("plan failed", "", "plan failed"),
                (None, "blocked", "traffic differs: blocked"),
                (None, "", "console failed"),
            ):
                check.return_value = detail
                apply.return_value = result
                requests = steps.copy()
                if not result:
                    requests.extend([
                        command(chr_console.FILTER_RULES, b"||||"),
                        command(chr_console.NAT_RULES, b"||||"),
                    ])
                dialogue = Dialogue(requests, trailing_read=b"log")
                event, _ = dialogue.verify("applied")
                self.assertEqual(event, expected)
            self.assertEqual(check.call_count, 2)

    def test_setup_output_refuses_proof_before_planning(self):
        read = b":put [/file/get api.crt contents]"
        pem = GUEST_CERTIFICATE.encode()
        reply = command(read, pem)
        with (
            patch("builtins.open", mock_open(read_data="setup")),
            patch.object(open_tofu, "apply") as apply,
        ):
            # An empty output here prints a blank line.
            for output in (b"", b"unexpected"):
                steps = identification() + [
                    command(b"setup", output),
                    reply,
                ]
                self.assert_refused(steps, "applied")
            apply.assert_not_called()
