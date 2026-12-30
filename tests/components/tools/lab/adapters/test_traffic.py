import os
import socket
import sys
from select import select
from unittest import TestCase
from unittest.mock import patch

from tools.lab.adapters import traffic
from tools.lab.adapters.chr_console import Cancelled
from tools.lab.models import packets
from tools.lab.models.connections import Check, Device


class TrafficTests(TestCase):
    def setUp(self):
        reader, writer = os.pipe()
        self.control = self.enterContext(os.fdopen(writer, "wb"))
        stream = self.enterContext(os.fdopen(reader))
        self.enterContext(patch.object(sys, "stdin", stream))
        self.enterContext(patch.multiple(
            traffic, LATE_SECONDS=0, REPLY_WAIT_SECONDS=0.005,
            SEND_WAIT_SECONDS=0.05,
        ))
        wire, peer = socket.socketpair(type=socket.SOCK_DGRAM)
        self.wire = self.enterContext(wire)
        self.peer = self.enterContext(peer)
        a = Device("a", "blue", "10.0.7.2", "left")
        b = Device("b", "blue", "10.0.7.3", "right")
        self.ping = Check(a, b, "ping", True, "a to b")
        self.back = Check(b, a, "ping", True, "b to a")
        self.wires = {"left": wire}

    def test_two_good_passes_between_real_socket_peers(self):
        wires = {**self.wires, "right": self.peer}
        checks = [self.ping, self.back]

        with patch.object(traffic, "MAX_PASSES", 1):
            result = traffic.try_all(wires, checks)
            self.assertIn("fewer than two", result)
        with patch.object(traffic, "MAX_PASSES", 2):
            self.assertEqual(traffic.try_all(wires, checks), "")

    def test_every_pass_needs_fresh_deliveries_and_replies(self):
        wires = {**self.wires, "right": self.peer}
        peer = packets.Network([self.ping, self.back])
        reply = peer.receive("right", packets.request(0, self.ping))

        def send(frame):
            if repeat == "delivery" or sent.call_count == complete:
                self.wire.sendall(frame)
            if repeat == "reply" or sent.call_count == complete:
                self.peer.sendall(reply)

        for repeat in ("delivery", "reply"):
            for complete, expected in (
                (None, "a to b blocked"),
                (1, "fewer than two complete passes"),
            ):
                with patch.object(
                    socket.socket, "send", side_effect=send
                ) as sent:
                    result = traffic.try_all(wires, [self.ping])
                self.assertEqual(sent.call_count, traffic.MAX_PASSES)
                self.assertIn(expected, result)

    def test_only_the_intended_peer_can_confirm_a_connection(self):
        network = packets.Network([self.ping, self.back])
        frame = packets.request(0, self.ping)
        tag = bytes.fromhex("8100 0007")

        for port, copy in (
            ("left", frame),
            ("right", frame[:12] + tag + frame[12:]),
            ("right", bytes(6) + frame[6:]),
        ):
            self.assertFalse(bool(network.receive(port, copy)))
            self.assertIn((0, "delivery"), network.pending)
        reply = network.receive("right", frame)
        self.assertNotIn((0, "delivery"), network.pending)

        network.receive("right", reply)
        network.receive("left", reply[:12] + tag + reply[12:])
        network.receive("left", reply[:30] + bytes(4) + reply[34:])
        network.receive("left", frame[:6] + reply[6:])
        self.assertIn((0, "reply"), network.pending)
        network.receive("left", reply)
        self.assertNotIn((0, "reply"), network.pending)
        self.assertFalse(network.violations)

        # A reset proves delivery to a peer, but no router login.
        tcp = self.ping._replace(service="tcp 22")
        peer = packets.Network([tcp, self.back])
        reset = peer.receive("right", packets.request(0, tcp))
        router = tcp.target._replace(port=None)
        network = packets.Network([tcp._replace(target=router)])
        network.receive("left", reset)
        self.assertTrue(network.pending)

        accepted = bytearray(reset)
        accepted[-7] = packets.SYN | packets.ACK  # TCP flags
        close = network.receive("left", accepted)
        self.assertFalse(network.pending)
        self.assertEqual(close[-7], packets.RESET)
        self.assertEqual(close[-16:-12], b"\0\0\0\1")  # TCP sequence

    def test_attempt_limit_avoids_the_open_tofu_ports(self):
        limit = traffic.MAX_CHECKS
        self.assertLess(packets.FIRST_PORT + limit - 1, 32768)
        checks = [self.ping] * (limit + 1)
        result = traffic.try_all(self.wires, checks)
        self.assertIn(str(limit), result)

    def test_control_eof_even_with_a_full_queue(self):
        self.wire.setblocking(False)
        with self.assertRaises(BlockingIOError):
            while True:
                self.wire.send(bytes(1000))

        result = traffic.try_all(self.wires, [self.ping])
        self.assertIn("CHR stopped taking packets", result)

        self.control.close()
        with self.assertRaises(Cancelled):
            traffic.try_all(self.wires, [self.ping])

    def test_control_eof_while_listening(self):
        def close_on_read(readers, writers, errors, timeout):
            self.assertFalse(self.control.closed)
            if not writers:
                self.control.close()
            return select(readers, writers, errors, timeout)

        with patch.object(traffic, "select", close_on_read):
            with self.assertRaises(Cancelled):
                traffic.try_all(self.wires, [self.ping])
