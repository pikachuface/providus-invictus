from itertools import product
from socket import inet_aton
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
            "lamp": {"own gateway": ["udp 53"],
                     "router": ["udp 8080"]},
        }
        ranges = [("tcp", 80, 443), ("tcp", 8080, 8083)]
        text = "vlan_id: 7\ngateway: 10.0.7.1"
        blue = connections.vlan_settings(text)
        self.checks = list(attempts(
            {"blue": blue}, PORTS, {"blue": {"lamp": 4}},
            allowed, bytes(6), bytes(6), ranges,
            {"10.0.7.1", "10.0.7.4", "10.0.7.5", "10.0.8.5"},
        ))

    def test_dhcp(self):
        blue = connections.vlan_settings(
            "vlan_id: 7\ngateway: 10.0.7.1\ndhcp_range:\n"
            "  start: 10.0.7.100\n  end: 10.0.7.199\n"
        )
        probes = attempts(
            {"blue": blue}, PORTS, {"blue": {"lamp": 4}},
            {}, bytes(6), bytes(6), addresses=["10.0.7.5"],
        )
        checks = [c for c in probes if c.service == "address"]
        pool = ("10.0.7.100", "10.0.7.199")
        offers = [(c.pair, c.offer_range) for c in checks]
        self.assertCountEqual(offers, [
            ("blue to router 10.0.7.1", pool),
            ("10.0.7.5 to router 10.0.7.1", pool),
            ("lamp to router 10.0.7.1", ("10.0.7.4", "10.0.7.4")),
            (f"internet to router {connections.WAN_ADDRESS}", None),
            ("port_1_wan as blue tagged to gateway", None),
            ("port_2_lab as blue untagged to gateway", None),
        ])
        closed = [c for c in self.checks if c.service == "address"]
        self.assertCountEqual([c.pair for c in closed],
                              [c.pair for c in checks])
        allowed = [c.source.name for c in closed if c.allowed]
        self.assertEqual(allowed, ["lamp"])

        tagged = {(c.source.port, c.source.name): c for c in checks
                  if c.source.tag == 7}
        router = inet_aton("10.0.7.1")
        wrong_dns = "got 10.0.7.150 with wrong DNS"
        for port, name, host, dns, fault in (
            ("port_2_lab", "blue", 100, router, ""),
            ("port_2_lab", "blue", 99, router, "got 10.0.7.99"),
            ("port_2_lab", "blue", 200, router, "got 10.0.7.200"),
            ("port_2_lab", "blue", 150, bytes(4), wrong_dns),
            ("port_2_lab", "lamp", 4, router, ""),
            ("port_1_wan", "blue", 100, router, "got 10.0.7.100"),
        ):
            check = tagged[port, name]
            net = packets.Network([check])
            request = packets.request(0, check)
            # Tagged Ethernet, IPv4 and UDP precede the DHCP header.
            offer = bytearray(request[46:286])
            offer[0], offer[16:20] = 2, inet_aton(f"10.0.7.{host}")
            offer += bytes((53, 1, 2, 3, 4)) + router
            offer += bytes((6, 4)) + dns + bytes((42, 4)) + router
            offer += b"\xff"
            udp = pack("!HHH2x", 67, 68, 8 + len(offer)) + offer
            addresses = router + b"\xff" * 4
            packet = packets._ip_packet(addresses, packets.UDP, udp)
            answer = request[:18] + packet
            # Another port, another tag or a cut frame must not count.
            net.receive("elsewhere", answer)
            net.receive(port, answer[:12] + answer[16:])
            net.receive(port, answer[:50])
            self.assertEqual(net.pending, net.required)
            self.assertFalse(net.violations)

            net.receive(port, answer)
            report = differences([check], net.violations, net.pending)
            expected = f"1 difference: {check.pair} {fault} (address)"
            self.assertEqual(report, expected if fault else "")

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
            and c.service == "ping"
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

    def test_open_router_reports_anything(self):
        pair = f"internet to router {connections.WAN_ADDRESS}"
        opened = {i: "open" for i, c in enumerate(self.checks)
                  if c.pair == pair and c.service != "address"}
        report = differences(self.checks, opened, set())
        self.assertIn(f"{pair} open (anything)", report)

    def test_aaaa_questions_follow_gateway_dns_access(self):
        probes = [(c.source.name, c.target.address, c.allowed)
                  for c in self.checks if c.service == "udp 53 AAAA"]
        self.assertCountEqual(probes, [
            ("blue", "10.0.7.1", False),
            ("lamp", "10.0.7.1", True),
            ("10.0.7.5", "10.0.7.1", False),
            ("internet", connections.WAN_ADDRESS, False),
        ])

    def test_router_dns_answers(self):
        dns = next(c for c in self.checks if not c.target.port
                   and c.service == "udp 53" and c.allowed)
        router = inet_aton(dns.target.address)
        addresses = router + inet_aton(dns.source.address)
        # DNS record: name pointer, A, IN, TTL and address length.
        record = pack("!HHHIH", 0xc00c, 1, 1, 300, 4)
        for service, query_type, error, answer, accepted in (
            ("udp 53", 1, 0, record + router, True),
            ("udp 53", 1, 0, record + bytes(4), False),
            ("udp 53", 1, 0, b"", False),
            ("udp 53 AAAA", 28, 0, b"", True),
            ("udp 53 AAAA", 28, 2, b"", False),
        ):
            check = dns._replace(service=service)
            network = packets.Network([check])
            request = packets.request(0, check)
            self.assertEqual(request[-4:-2], pack("!H", query_type))
            # Tagged Ethernet, IP and UDP precede the DNS message.
            frame = request[6:12] + request[:6] + request[12:18]
            flags = pack("!HHH", 0x8100 | error, 1, bool(answer))
            reply = request[46:48] + flags + request[54:] + answer
            ports = pack("!HH", 53, packets.FIRST_PORT)
            packet = packets._ipv4(addresses, packets.UDP, ports,
                                   payload=reply)

            network.receive(check.source.port, frame + packet)
            self.assertEqual(not network.pending, accepted, service)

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

        link = packets._mac(check.source) + frame[6:]
        header[12:] = original[16:20] + original[12:16]
        for peer in (None, "right"):
            target = check.target._replace(port=peer)
            probe = check._replace(allowed=True, target=target)
            network = packets.Network([probe])
            network.receive(probe.source.port, link + header + error)
            self.assertIs((0, "reply") in network.pending, not peer)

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
        devices["trusted"] = {"desk": 10}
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
            connections.validate(set(devices) | {"red"} | reserved)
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
            "desk=10",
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
