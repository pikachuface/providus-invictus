"""Verify a fresh CHR guest through its private serial pipes."""

import select
import sys

from tools.lab.models import chr_interfaces


CONSOLE_FAILURE = "console failed"
LOGIN = b"admin+ct250w"
PASSWORD = LOGIN + b"\r\nPassword: "
LICENCE = b"\r\nDo you want to see the software license? [Y/n]: "
CHANGE = (
    b"Change your password (Ctrl-C to skip)"
    b"\r\n\r\r\r\x1b[9999Bnew password> "
)
PROMPT = b"\r\r\r\x1b[9999B[admin@CHR] > "
PROMPTS = (PASSWORD, LICENCE, CHANGE, PROMPT)
SKIPPED = b"\rnew password> \r\n\r" + PROMPT
INVENTORY = (
    b':foreach i in=[/interface/ethernet/find] do={'
    b':local p [/interface/ethernet/get $i];'
    b':put ( ($p->"name") . "," . ($p->"default-name") . "," . '
    b'($p->"mac-address") . "," . ($p->"orig-mac-address"))}'
)
CLIENT_COUNT = b":put [:len [/ip/dhcp-client/find]]"
CLIENT_INTERFACE = b":put [/ip/dhcp-client/get [find] interface]"


class ProofRefused(Exception):
    """A live CHR guest answered with an unexpected response."""


class _Cancelled(Exception):
    """The supervisor closed its control pipe."""


def _reply_complete(reply, previous_size, ending):
    # A prompt can span two reads or precede more data.
    complete = False
    for prompt in PROMPTS:
        start = max(0, previous_size - len(prompt) + 1)
        index = reply.find(prompt, start)
        if index < 0:
            continue
        if prompt != ending:
            raise ProofRefused("Unexpected CHR prompt.")
        if index + len(prompt) != len(reply):
            raise ProofRefused("Unexpected data after CHR prompt.")
        complete = True
    return complete


class _Console:
    def __init__(self, guest, remaining):
        self.guest = guest
        self.remaining = remaining

    def _serial_ready(self, timeout):
        serial = self.guest.stdout
        ready, _, _ = select.select(
            [sys.stdin, serial], [], [], timeout
        )
        if sys.stdin in ready:
            if sys.stdin.buffer.read(1):
                raise ValueError("Expected control pipe closure.")
            raise _Cancelled
        if self.guest.poll() is not None:
            raise ValueError("CHR exited during verification.")
        return serial in ready

    def require_quiet(self):
        if self._serial_ready(timeout=0):
            # A readable pipe may signal EOF instead of extra data.
            self.read(1)
            raise ProofRefused("Unexpected pending CHR output.")

    def wait_for_reply(self):
        self._serial_ready(timeout=None)
        return self.read(self.remaining + 1)

    def read(self, size):
        chunk = self.guest.stdout.read(size)
        if not chunk:
            raise ValueError("CHR serial output closed.")
        self.remaining -= len(chunk)
        if self.remaining < 0:
            raise ValueError("CHR serial output limit exceeded.")
        return chunk

    def exchange(self, request, ending):
        self.require_quiet()
        if self.remaining < len(ending):
            raise ValueError("CHR serial output limit exceeded.")
        if self.guest.stdin.write(request) != len(request):
            raise ValueError("Incomplete CHR console write.")

        # The supervisor bounds elapsed time. All replies share
        # the worker's remaining byte allowance, including echoes.
        reply = bytearray()
        while True:
            chunk = self.wait_for_reply()

            previous_size = len(reply)
            reply.extend(chunk)
            if _reply_complete(reply, previous_size, ending):
                return bytes(reply)

    def command(self, text):
        reply = self.exchange(text + b"\r", PROMPT)
        echo = text + b"\r\n\r"
        ending = b"\r\n" + PROMPT
        if not reply.startswith(echo) or not reply.endswith(ending):
            raise ProofRefused("Invalid CHR command response.")
        result = reply[len(echo):-len(ending)]
        if not result.isascii():
            raise ProofRefused("Invalid CHR result encoding.")
        return result.decode("ascii")


def _authenticate(console, marker):
    if console.exchange(LOGIN + b"\r", PASSWORD) != PASSWORD:
        raise ProofRefused("Unexpected CHR password prompt.")
    console.exchange(b"\r", LICENCE)
    console.exchange(b"n", CHANGE)
    if console.exchange(b"\x03", PROMPT) != SKIPPED:
        raise ProofRefused("CHR password change was not skipped.")

    # The complete marker must never appear in the terminal echo.
    middle = len(marker) // 2
    proof = f':put ("{marker[:middle]}" . "{marker[middle:]}")'
    if console.command(proof.encode("ascii")) != marker:
        raise ProofRefused("Missing CHR login proof.")


def _identify(console, addresses):
    rows = console.command(INVENTORY).split("\r\n")
    if console.command(CLIENT_COUNT) != "1":
        raise ProofRefused("Expected one CHR DHCP client.")
    client = console.command(CLIENT_INTERFACE)
    try:
        return chr_interfaces.identify(addresses, rows, client)
    except ValueError:
        raise ProofRefused("Unexpected CHR inventory.") from None


def verify(guest, marker, addresses, goal, remaining):
    """Start after the versioned login prompt.

    Control pipe EOF cancels the proof. Serial EOF is an error.
    """
    if goal not in ("authenticated", "identified"):
        raise ValueError("Invalid CHR console goal.")
    if addresses != chr_interfaces.addresses(marker):
        raise ValueError("Unexpected CHR address assignment.")

    console = _Console(guest, remaining)
    try:
        _authenticate(console, marker)
        if goal == "identified":
            _identify(console, addresses)
        console.require_quiet()
    except _Cancelled:
        return None
    except ProofRefused:
        return CONSOLE_FAILURE, console.remaining
    return goal, console.remaining
