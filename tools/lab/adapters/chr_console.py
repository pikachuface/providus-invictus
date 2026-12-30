"""Verify the CHR console and open the path for OpenTofu."""

import os
import re
import select
import sys
from ipaddress import IPv4Network

from tools.lab.models import chr_interfaces


CONSOLE_FAILURE = "console failed"
SCRIPT = "/console.rsc"
PASSWORD_BYTES = 16
LOGIN_NAME = b"admin+ct250w"
PASSWORD_PROMPT = LOGIN_NAME + b"\r\nPassword: "
LICENCE_PROMPT = (
    b"\r\nDo you want to see the software license? [Y/n]: "
)
PASSWORD_CHANGE_PROMPT = (
    b"Change your password (Ctrl-C to skip)"
    b"\r\n\r\r\r\x1b[9999Bnew password> "
)
SHELL_PROMPT = b"\r\r\r\x1b[9999B[admin@CHR] > "
PROMPTS = (
    PASSWORD_PROMPT,
    LICENCE_PROMPT,
    PASSWORD_CHANGE_PROMPT,
    SHELL_PROMPT,
)
SKIP_REPLY = b"\rnew password> \r\n\r" + SHELL_PROMPT
INVENTORY = (
    b':foreach i in=[/interface/ethernet/find] do={'
    b':local p [/interface/ethernet/get $i];'
    b':put ( ($p->"name") . "," . ($p->"default-name") . "," . '
    b'($p->"mac-address") . "," . ($p->"orig-mac-address"))}'
)
CLIENT_COUNT = b":put [:len [/ip/dhcp-client/find]]"
CLIENT_INTERFACE = b":put [/ip/dhcp-client/get [find] interface]"


def _query(table):
    # Keep a last line even for an empty table. command() refuses
    # responses without output.
    return (
        b':foreach r in=[/ip/firewall/TABLE/find] do={:local v '
        b'[/ip/firewall/TABLE/get $r];:put (($v->"protocol") . '
        b'"|" . ($v->"dst-port") . "|" . ($v->"src-address") . '
        b'"|" . ($v->"dst-address") . "|" . '
        b'($v->"to-addresses"))}; :put "||||"'
    ).replace(b"TABLE", table)


FILTER_RULES = _query(b"filter")
NAT_RULES = _query(b"nat")

# RouterOS marks new rules invalid until they take effect.
# An earlier plan can pass even if the rules lock OpenTofu out.
# Interface list changes can take 1.1 seconds and show no flag.
# Without the delay the traffic check can miss a listed VLAN.
WAIT_FOR_RULES = (
    b":while ([:len [/ip/firewall/filter/find invalid]]>0) "
    b"do={:delay 100ms}; :delay 2s"
)


class ProofRefused(Exception):
    """A live CHR guest answered with an unexpected response."""


class Cancelled(Exception):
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
    def __init__(self, guest, remaining_bytes):
        self.guest = guest
        self.remaining_bytes = remaining_bytes

    def _serial_ready(self, timeout):
        serial = self.guest.stdout
        ready, _, _ = select.select(
            [sys.stdin, serial], [], [], timeout
        )
        if sys.stdin in ready:
            if sys.stdin.buffer.read(1):
                raise ValueError("Expected control pipe closure.")
            raise Cancelled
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
        return self.read(self.remaining_bytes + 1)

    def read(self, size):
        chunk = self.guest.stdout.read(size)
        if not chunk:
            raise ValueError("CHR serial output closed.")
        self.remaining_bytes -= len(chunk)
        if self.remaining_bytes < 0:
            raise ValueError("CHR serial output limit exceeded.")
        return chunk

    def exchange(self, request, ending):
        self.require_quiet()
        if self.remaining_bytes < len(ending):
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

    def configure(self, text):
        """RouterOS replies to successful setup with a prompt only."""
        reply = self.exchange(text + b"\r", SHELL_PROMPT)
        if reply != text + b"\r\n\r" + SHELL_PROMPT:
            raise ProofRefused("Unexpected setup output.")

    def command(self, text):
        reply = self.exchange(text + b"\r", SHELL_PROMPT)
        echo = text + b"\r\n\r"
        ending = b"\r\n" + SHELL_PROMPT
        if not reply.startswith(echo) or not reply.endswith(ending):
            raise ProofRefused("Invalid CHR command response.")
        result = reply[len(echo):-len(ending)]
        if not result.isascii():
            raise ProofRefused("Invalid CHR result encoding.")
        return result.decode("ascii")


def _authenticate(console, marker):
    reply = console.exchange(LOGIN_NAME + b"\r", PASSWORD_PROMPT)
    if reply != PASSWORD_PROMPT:
        raise ProofRefused("Unexpected CHR password prompt.")
    console.exchange(b"\r", LICENCE_PROMPT)
    console.exchange(b"n", PASSWORD_CHANGE_PROMPT)
    if console.exchange(b"\x03", SHELL_PROMPT) != SKIP_REPLY:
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
    dhcp_interface = console.command(CLIENT_INTERFACE)
    try:
        return chr_interfaces.identify(
            addresses, rows, dhcp_interface
        )
    except ValueError:
        raise ProofRefused("Unexpected CHR inventory.") from None


def _open_path(console, factory_names, addresses):
    workstation = "port_3_personal_workstation"
    # Reserve a separate suffix outside the synthetic NIC indices.
    bridge_mac = addresses[workstation].rsplit(":", 1)[0] + ":F0"
    router_password = os.urandom(PASSWORD_BYTES).hex()
    values = {
        "<port 3 factory name>": factory_names[workstation],
        "<bridge MAC>": bridge_mac,
        "<admin password>": os.urandom(PASSWORD_BYTES).hex(),
        "<opentofu password>": router_password,
    }
    with open(SCRIPT) as source:
        script = source.read()
    for placeholder, value in values.items():
        script = script.replace(placeholder, value)
    for line in script.splitlines():
        if line and not line.startswith("#"):
            console.configure(line.encode("ascii"))

    reply = console.command(b":put [/file/get api.crt contents]")
    router_certificate = reply.replace("\r\n", "\n").strip() + "\n"
    if not re.fullmatch(
        r"-----BEGIN CERTIFICATE-----\n"
        r"(?:[A-Za-z0-9+/]+\n)*[A-Za-z0-9+/]+={0,2}\n"
        r"-----END CERTIFICATE-----\n", router_certificate,
    ):
        raise ProofRefused("Expected one public certificate.")

    return (
        dict(factory_names=factory_names, bridge_mac=bridge_mac),
        router_password, router_certificate,
    )


def _rule_ports_and_addresses(console):
    ranges, rule_addresses = [], set()
    rows = console.command(FILTER_RULES).splitlines()
    rows.extend(console.command(NAT_RULES).splitlines())
    for row in rows:
        try:
            protocol, ports, src, dst, to_address = row.split("|")
            for field in (src, dst, to_address):
                for part in field.lstrip("!").split("-"):
                    if not part:
                        continue
                    block = IPv4Network(part, strict=False)
                    if block.prefixlen > 24:
                        rule_addresses.add(str(block[0]))
                        rule_addresses.add(str(block[-1]))
            if not ports or protocol not in ("tcp", "udp"):
                continue
            for item in ports.lstrip("!").split(","):
                start, _, end = item.partition("-")
                last = int(end or start)
                ranges.append((protocol, int(start), last))
        except ValueError:
            raise ProofRefused("Invalid firewall rule.") from None
    return ranges, rule_addresses


def verify(
    guest, marker, addresses, goal, remaining_bytes, wires=None,
):
    """Start after the versioned login prompt.

    Control pipe EOF cancels the proof. Serial EOF is an error.
    """
    if goal not in ("authenticated", "identified", "applied"):
        raise ValueError("Invalid CHR console goal.")
    if addresses != chr_interfaces.addresses(marker):
        raise ValueError("Unexpected CHR address assignment.")

    console = _Console(guest, remaining_bytes)
    try:
        _authenticate(console, marker)
        if goal in ("identified", "applied"):
            factory_names = _identify(console, addresses)
        if goal == "applied":
            # Only this goal mounts these modules.
            from tools.lab.adapters import open_tofu, traffic

            (
                hardware, router_password, router_certificate
            ) = _open_path(console, factory_names, addresses)
            failure = open_tofu.apply(
                hardware, router_password, router_certificate,
                lambda: console.configure(WAIT_FOR_RULES),
            )
            # Keep OpenTofu's reason. A quiet check could replace it
            # with a console failure.
            if failure:
                return failure, console.remaining_bytes
            detail = traffic.verify(
                wires, hardware, addresses,
                *_rule_ports_and_addresses(console),
            )
            if detail:
                reason = f"traffic differs: {detail}"
                return reason, console.remaining_bytes
        console.require_quiet()
    except Cancelled:
        return None
    except ProofRefused:
        return CONSOLE_FAILURE, console.remaining_bytes
    return goal, console.remaining_bytes
