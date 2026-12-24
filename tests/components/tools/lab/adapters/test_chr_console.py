import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.lab.adapters import chr_console
from tools.lab.models.chr_interfaces import addresses


MARKER = "0123456789abcdef"
PROMPT = b"\r\r\r\x1b[9999B[admin@CHR] > "
PROOF = b':put ("01234567" . "89abcdef")'
INVENTORY = (
    b':foreach i in=[/interface/ethernet/find] do={'
    b':local p [/interface/ethernet/get $i];'
    b':put ( ($p->"name") . "," . ($p->"default-name") . "," . '
    b'($p->"mac-address") . "," . ($p->"orig-mac-address"))}'
)
COUNT = b":put [:len [/ip/dhcp-client/find]]"
CLIENT = b":put [/ip/dhcp-client/get [find] interface]"


def command(text, result):
    reply = text + b"\r\n\r" + result + b"\r\n" + PROMPT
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
        (b"\x03", b"\rnew password> \r\n\r" + PROMPT),
        command(PROOF, result),
    ]


def inventory(ports=(1, 4, 2, 3, 7, 5, 8, 6, 9)):
    rows = []
    for index, port in enumerate(ports, start=1):
        mac = f"02:01:23:45:67:0{port}"
        rows.append(f"ether{index},ether{index},{mac},{mac}")
    return "\r\n".join(reversed(rows)).encode()


def inventory_commands():
    return [
        command(INVENTORY, inventory()),
        command(COUNT, b"1"),
        command(CLIENT, b"ether1"),
    ]


def identification():
    return login() + inventory_commands()


class Dialogue:
    """Release each reply only after its exact request."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.pending = b""
        self.fragment = None
        self.control = Mock()
        self.control.buffer = io.BytesIO()
        self.cancel = False
        self.eof_after_last_reply = False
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
        eof = self.eof_after_last_reply and not self.steps
        if self.pending or eof or timeout is None:
            ready.append(self.guest.stdout)
        return ready, [], []

    def verify(
        self, goal="authenticated", remaining=64 * 1024, marker=MARKER
    ):
        with (
            patch.object(sys, "stdin", self.control),
            patch.object(chr_console.select, "select", self.select),
        ):
            return chr_console.verify(
                self.guest, marker, addresses(marker), goal, remaining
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
        for goal, nics in (
            ("ready", assigned),
            ("identified", other),
        ):
            with self.assertRaises(ValueError):
                chr_console.verify(guest, MARKER, nics, goal, 1024)
        self.assertFalse(guest.stdin.write.called)

    def test_fragmented_login_stops_after_distinct_proof(self):
        steps = login()
        dialogue = Dialogue(steps)
        dialogue.fragment = 1
        allowance = sum(len(reply) for _, reply in steps)

        outcome = dialogue.verify(remaining=allowance)

        self.assertEqual(outcome, ("authenticated", 0))
        self.assertFalse(dialogue.steps)
        self.assertFalse(MARKER.encode() in PROOF)

    def test_challenge_changes_with_the_run(self):
        steps = login()
        second = "fedcba9876543210"
        proof = b':put ("fedcba98" . "76543210")'
        steps[-1] = command(proof, second.encode())

        allowance = sum(len(reply) for _, reply in steps)
        outcome = Dialogue(steps).verify(
            marker=second, remaining=allowance
        )
        self.assertEqual(outcome, ("authenticated", 0))

        steps[-1] = command(proof, MARKER.encode())
        outcome = Dialogue(steps).verify(
            marker=second, remaining=allowance
        )
        self.assertEqual(outcome, ("console failed", 0))

    def test_wrong_challenge_stops_before_inventory(self):
        commands = inventory_commands()
        dialogue = Dialogue(login(b"fedcba9876543210") + commands)

        event, _ = dialogue.verify("identified")

        self.assertEqual(event, "console failed")
        self.assertEqual(dialogue.steps, commands)

    def test_dhcp_client_follows_wan_to_ether4(self):
        rows = inventory(ports=(4, 2, 3, 1, 7, 5, 8, 6, 9))
        steps = identification()
        steps[-3] = command(INVENTORY, rows)

        steps[-1] = command(CLIENT, b"ether4")
        event, _ = Dialogue(steps).verify("identified")
        self.assertEqual(event, "identified")

        steps[-1] = command(CLIENT, b"ether1")
        self.assert_refused(steps, "identified")

    def test_identification_uses_one_budget_and_no_output(self):
        steps = identification()
        received = sum(len(reply) for _, reply in steps)
        spare = 17
        allowance = received + spare
        dialogue = Dialogue(steps)
        output = io.StringIO()

        with redirect_stdout(output), redirect_stderr(output):
            outcome = dialogue.verify("identified", allowance)

        self.assertEqual(outcome, ("identified", spare))
        self.assertFalse(dialogue.steps)
        self.assertFalse(output.getvalue())

        with self.assertRaisesRegex(ValueError, "limit"):
            Dialogue(steps).verify("identified", received - 1)

    def test_exhausted_budget_prevents_input(self):
        for remaining in (0, -1):
            dialogue = Dialogue(login())

            with self.assertRaisesRegex(ValueError, "limit"):
                dialogue.verify(remaining=remaining)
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
                for wrong in (reply + b"x", PROMPT, PROMPT + reply):
                    invalid = steps[:index] + [(request, wrong)]
                    self.assert_refused(invalid)

        request, reply = steps[0]
        self.assert_refused([(request, b"private" + reply)])

    def test_echo_or_stale_result_cannot_prove_login(self):
        steps = login()
        request, reply = steps.pop()
        marker = MARKER.encode()
        for invalid in (
            request + b"\n\r" + PROMPT,
            marker + b"\r\n" + PROMPT,
            reply.replace(marker, b"fedcba9876543210"),
            reply.replace(marker, marker + b" "),
            reply.replace(marker, marker + b"\r\n" + marker),
            b"private" + reply,
            reply + b"x",
        ):
            self.assert_refused(steps + [(request, invalid)])

    def test_bad_inventory_or_dhcp_cannot_prove_identity(self):
        rows = inventory()
        for index, step in (
            (-3, command(INVENTORY, rows.split(b"\r\n", 1)[1])),
            (-3, command(INVENTORY, rows + b",extra")),
            (-3, command(INVENTORY, rows.replace(b"07", b"08", 1))),
            (-3, command(INVENTORY, rows.replace(b"07", b"08"))),
            (-3, command(INVENTORY, rows.replace(b"07", b"10"))),
            (-3, command(INVENTORY, rows.replace(b"ether1", b"wan"))),
            (-3, command(INVENTORY, rows + b"\xff")),
            (-2, command(COUNT, b"0")),
            (-2, command(COUNT, b"2")),
            (-1, command(CLIENT, b"ether2")),
            (-1, command(CLIENT, b"ether1\r\nether1")),
        ):
            steps = identification()
            steps[index] = step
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
        allowance = sum(len(reply) for _, reply in steps)
        request, reply = steps.pop()
        steps.append((request, reply + b"x"))
        dialogue = Dialogue(steps)
        dialogue.fragment = len(reply)
        outcome = dialogue.verify(remaining=allowance + 1)
        self.assertEqual(outcome, ("console failed", 0))

        dialogue = Dialogue(steps)
        dialogue.fragment = len(reply)
        with self.assertRaisesRegex(ValueError, "limit"):
            dialogue.verify(remaining=allowance)

    def test_serial_eof_after_prompt_is_a_transport_error(self):
        dialogue = Dialogue(login())
        dialogue.eof_after_last_reply = True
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
