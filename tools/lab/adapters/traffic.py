"""Play both ends of each connection on the guest's private cables."""

import os
import sys
from itertools import batched, islice
from select import select
from time import monotonic

from tools.lab.adapters.chr_console import Cancelled
from tools.lab.adapters.open_tofu import WORK
from tools.lab.models import access, connections, packets


# CHR's queues hold about 50 frames, including replies.
GROUP_SIZE = 20
QUIET_SECONDS = 0.002  # Let the queues drain between groups.
SEND_WAIT_SECONDS = 2
REPLY_WAIT_SECONDS = 1
# A forbidden reply can arrive after the last good one.
LATE_SECONDS = 0.5
# Ports can take several seconds to start forwarding.
MAX_PASSES = 8
GOOD_PASSES = 2
# Port 3 shares a cable with OpenTofu. Keep FIRST_PORT plus the
# check number below OpenTofu's ephemeral ports.
MAX_CHECKS = 12000
FRAME_BYTES = 2048


def _wait(readers, writers, until):
    remaining = until - monotonic()
    if remaining <= 0:
        return []
    ready, writable, _ = select(
        [sys.stdin, *readers], writers, [], remaining
    )
    if sys.stdin in ready:
        if sys.stdin.buffer.read(1):
            raise ValueError("Expected control pipe closure.")
        raise Cancelled
    return ready + writable


def try_all(wires, checks):
    # Send forbidden attempts first so they have time to arrive.
    checks = sorted(islice(checks, MAX_CHECKS + 1),
                    key=lambda check: check.allowed)
    if len(checks) > MAX_CHECKS:
        return f"more than {MAX_CHECKS} connections"
    network = packets.Network(checks)
    frames = [
        (wires[c.source.port], packets.request(i, c))
        for i, c in enumerate(checks)
    ]
    good_passes = 0
    missing = network.required.copy()
    port_of = {wire: port for port, wire in wires.items()}

    def send(wire, frame):
        if not _wait([], [wire], monotonic() + SEND_WAIT_SECONDS):
            raise TimeoutError
        wire.send(frame)

    def listen(until):
        ready = _wait(port_of, [], until)
        for wire in ready:
            frame = wire.recv(FRAME_BYTES)
            reply = network.receive(port_of[wire], frame)
            if reply:
                send(wire, reply)
        return bool(ready)

    try:
        for _ in range(MAX_PASSES):
            # A good pass needs fresh deliveries and replies.
            # Keep evidence of forbidden traffic across passes.
            network.pending = network.required.copy()

            for group in batched(frames, GROUP_SIZE):
                for wire, frame in group:
                    send(wire, frame)
                while listen(monotonic() + QUIET_SECONDS):
                    pass

            until = monotonic() + REPLY_WAIT_SECONDS
            while network.pending and listen(until):
                pass
            missing.intersection_update(network.pending)
            if network.pending:
                continue
            # The first pass can lose packets during ARP lookup.
            # A second pass can reveal a forbidden opening.
            good_passes += 1
            if good_passes == GOOD_PASSES:
                break

        late = monotonic() + LATE_SECONDS
        while listen(late):
            pass
    except TimeoutError:
        return "CHR stopped taking packets"
    result = connections.differences(
        checks, network.violations, missing & network.pending
    )
    if not result and good_passes < GOOD_PASSES:
        return "fewer than two complete passes"
    return result


def verify(wires, hardware, addresses, ranges, rule_addresses):
    vlans = {}
    folder = f"{WORK}/vlans"
    for filename in sorted(os.listdir(folder)):
        name = filename.removesuffix(".yaml")
        with open(f"{folder}/{filename}") as source:
            vlans[name] = connections.vlan_settings(source.read())

    def mac(text):
        return bytes.fromhex(text.replace(":", ""))

    checks = connections.attempts(
        vlans, access.PORTS, access.DEVICES, access.ALLOWED,
        mac(hardware["bridge_mac"]), mac(addresses["port_1_wan"]),
        ranges, rule_addresses,
    )
    return try_all(wires, checks)
