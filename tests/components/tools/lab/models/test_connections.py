from itertools import product
from struct import pack
from unittest import TestCase
from unittest.mock import patch

from tools.lab.execution.supervisor import console_failure
from tools.lab.models import access, chr_interfaces, connections
from tools.lab.models import packets
from tools.lab.models.connections import attempts, differences


PORTS = {
    "port_1_wan": {"untagged": "internet"},
    "port_2_lab": {"tagged": ["blue"]},
}


class ConnectionTests(TestCase):
    @patch.object(access, "MAC_WINBOX_VLAN", "blue")
    def setUp(self):
        allowed = {
            "blue": {"internet": ["tcp 80", "tcp 81", "udp 53"]},
            "lamp": {"router": ["udp 8080"]},
        }
        ranges = [("tcp", 80, 443), ("tcp", 8080, 8083)]
        self.checks = list(attempts(
            {"blue": (7, "10.0.7.1")}, PORTS, {"blue": {"lamp": 4}},
            allowed, bytes(6), bytes(6), ranges,
            {"10.0.7.1", "10.0.7.4", "10.0.7.5", "10.0.8.5"},
        ))

    def test_mac_access_for_every_device(self):
        mac = [c for c in self.checks
               if c.target.name == "router by MAC address"]
        devices = ["blue", "lamp", "10.0.7.5", "internet"]
        requests = {
            "WinBox": (0, 0x0F90),
            "Telnet": (0, 0x0015),
            "ping":   (4, 0),
        }
        probes = [(c.source.name, c.service) for c in mac]
        self.assertCountEqual(probes, product(devices, requests))
        pairs = [(c.source.name, c.service) for c in mac if c.allowed]
        expected = [("blue", "WinBox"), ("lamp", "WinBox"),
                    ("10.0.7.5", "WinBox")]
        self.assertCountEqual(pairs, expected)

        network = packets.Network(mac)
        for i, check in enumerate(mac):
            frame = packets.request(i, check)
            head, udp = frame[:-36], frame[-36:]  # 8 + 28 bytes.
            kind, client = requests[check.service]
            self.assertEqual(udp[2:4], pack("!H", 20561))
            self.assertEqual(udp[8:26], pack(
                "!BB6s6sHH", 1, kind, frame[6:12],
                check.source.router_mac, i, client,
            ))
            if check.service == "ping":
                self.assertNotEqual(udp[6:8], bytes(2))
            network.receive("elsewhere", frame)
            self.assertNotIn(i, network.violations)

            reply = head[6:12] + head[:6] + head[12:]
            if check.service != "ping":
                udp = udp[2:4] + udp[:2] + udp[4:]
            network.receive("elsewhere", reply + udp)
            if check.allowed:
                self.assertIn((i, "reply"), network.pending)
                network.receive(check.source.port, reply + udp)
            else:
                self.assertEqual(network.violations[i], "open")

        self.assertFalse(network.pending)
        text = differences(mac, network.violations, network.pending)
        pair = "internet to router by MAC address"
        self.assertIn(f"{pair} open (Telnet, WinBox, ping)", text)

    def test_rule_addresses_and_ranges_grant_nothing(self):
        clients = {}
        for c in self.checks:
            if c.target.address == "198.51.100.7":
                services = clients.setdefault(c.source.name, {})
                services[c.service] = c.allowed

        self.assertEqual(set(clients), {"lamp", "blue", "10.0.7.5"})
        for services in clients.values():
            self.assertTrue(services["tcp 80"])
            self.assertIs(services.get("tcp 82"), False)
            self.assertIs(services.get("tcp 443"), False)
            self.assertIs(services.get("tcp 8084"), False)
            self.assertIs(services.get("udp 8081"), False)

        excluded = [("udp", 1024, 65535)]
        self.assertIn("udp 1", connections._services({}, excluded))

    def test_only_a_forbidden_tag_tries_the_neighbour_on_wan(self):
        visitors = [
            (c.source.tag, c.target.address) for c in self.checks
            if c.source.port == "port_1_wan"
            and c.source.vlan == "blue" and not c.allowed
        ]
        self.assertCountEqual(visitors, [
            (None, "10.0.7.1"),
            (7, "10.0.7.1"),
            (7, "10.0.7.202"),
        ])

    def test_a_good_copy_never_erases_wrong_delivery(self):
        check = next(c for c in self.checks
                     if c.pair == "lamp to internet" and c.allowed)
        target = check.target
        wan = check.source._replace(
            address="192.0.2.2", tag=None,
            router_mac=packets._mac(target),
        )
        sent = check._replace(source=wan)
        other = sent.target._replace(address="10.0.7.5")
        checks = [check, check._replace(allowed=False)]
        for changed, fault in (
            (sent._replace(target=other), "to 10.0.7.5"),
            (sent._replace(service="tcp 30000"), "on tcp 30000"),
            (check, "from 10.0.7.4"),
        ):
            network = packets.Network(checks)
            for packet in (changed, sent):
                frame = packets.request(0, packet)
                network.receive(sent.target.port, frame)
            network.receive("elsewhere", packets.request(1, changed))
            text = differences(
                checks, network.violations, network.pending
            )
            self.assertIn(f"lamp to internet {fault}", text)
            self.assertIn("lamp to internet open", text)

    def test_udp_answers_and_port_unreachable(self):
        check = next(c for c in self.checks if not c.target.port
                     and c.service == "udp 53" and not c.source.tag)
        original = packets.request(0, check)[14:42]
        network = packets.Network([check])
        for code in (0, 3):
            # ICMP error followed by the IP header and eight bytes.
            error = bytes([3, code]) + bytes(6) + original
            header = bytearray(original[:20])
            header[9] = packets.ICMP
            header[2:4] = pack("!H", len(header) + len(error))
            frame = bytes(12) + pack("!H", packets.IPV4)
            network.receive(check.source.port, frame + header + error)
            self.assertEqual(bool(network.violations), code == 3)

        for payload in (b"reply", b"", b"?"):
            length = 8 + len(payload)
            ports = pack("!HHH2x", 53, packets.FIRST_PORT, length)
            reverse = bytearray(original[:20])
            reverse[12:] = original[16:20] + original[12:16]
            reverse[2:4] = pack("!H", len(reverse) + length)
            network = packets.Network([check])
            reply = frame + reverse + ports + payload
            network.receive("elsewhere", reply)
            self.assertEqual(network.violations, {0: "open"})

        # Both ports and the sender match a reply to another client.
        first = packets.FIRST_PORT
        denied = check._replace(service=f"udp {first + 1}")
        client = check.source._replace(address="10.0.7.9")
        allowed = check._replace(
            source=client, target=check.source,
            service=f"udp {first}", allowed=True,
        )
        network = packets.Network([denied, allowed])
        network.receive("elsewhere", packets.request(0, denied))
        self.assertEqual(network.violations, {0: "open"})

    def test_bad_entries_and_missing_vlan_reported_together(self):
        reserved = {"internet", "router", "own gateway", "every VLAN"}
        tagged = ["blue", "pink", *sorted(reserved)]
        ports = {**PORTS, "port_2_lab": {"tagged": tagged}}
        # Port 2 already uses .202. Two devices also claim .4.
        devices = {"blue": {
            "lamp": 202, "a": 4, "b": 4, "Bad": 5, "x" * 41: 6,
        }}
        allowed = {
            "orange": {},
            "blue": {"guest": "tcp 80", "router": ["tcp 080"]},
        }
        with (
            patch.object(chr_interfaces, "ROLES", (*PORTS, "lost")),
            patch.multiple(access, PORTS=ports, DEVICES=devices,
                           ALLOWED=allowed, MAC_WINBOX_VLAN="pink"),
            self.assertRaises(ValueError) as error,
        ):
            connections.validate({"blue", "red"} | reserved)
        message = str(error.exception)
        for name in reserved:
            self.assertIn(f"reserved VLAN {name!r}", message)
        for entry in (
            "access.py: wrong or missing",
            "PORTS lacks 'lost'",
            "PORTS lacks 'red'",
            "MAC_WINBOX_VLAN: unknown VLAN 'pink'",
            "no input file vlans/pink.yaml",
            "DEVICES: invalid name 'Bad'",
            "x" * 41,
            "lamp=202",
            "b=4",
            "ALLOWED: 'tcp 80' is not a list",
            "ALLOWED: unknown source 'orange'",
            "ALLOWED: unknown destination 'guest'",
            "ALLOWED: invalid service 'tcp 080'",
        ):
            self.assertIn(entry, message)

    def test_report_counts_faults_and_limits_complete_services(self):
        # The longest pair in the original site had 82 characters.
        check = self.checks[0]._replace(pair="x" * 82)
        checks = [check._replace(service=f"tcp {n}")
                  for n in range(50000, 50048)]
        faults = {i: f"from 198.51.100.{100 + i // 8}"
                  for i in range(len(checks))}
        text = differences(checks, faults, set())
        self.assertTrue(text.startswith("6 differences: "))
        self.assertEqual(text.count("; "), 4)
        self.assertIn("tcp 50005 and 2 more", text)
        reason = f"traffic differs: {text}"
        self.assertTrue(console_failure("applied", reason))
