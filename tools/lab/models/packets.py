"""IPv4 frames for the isolated CHR cables.

Each check's number travels as the ping ID or as the source port
minus FIRST_PORT. CHR's NAT kept both, so a forwarded packet and
its reply still identify the same check. DHCP uses the transaction ID.
"""

from socket import inet_aton, inet_ntoa
from struct import pack, unpack, unpack_from

from .connections import DNS_AAAA, DOMAIN
from .connections import INTERNET_HOST, WAN_GATEWAY, delivery_error
from .connections import ROUTER_BY_MAC, client_mac


VLAN, IPV4, ARP = 0x8100, 0x0800, 0x0806
ICMP, TCP, UDP = 1, 6, 17
SYN, RESET, ACK = 0x02, 0x04, 0x10
ECHO, REPLY = 8, 0
PORT_UNREACHABLE = bytes((3, 3))
FIRST_PORT = 20000
IPV4_NO_OPTIONS = 0x45
IP_HEADER = 20
TCP_HEADER = 20
TTL = 64
WINDOW = 1024
MAC_SERVER_PORT = 20561
# Packet type (session start or ping) and client identifier.
MAC_REQUESTS = {
    "WinBox": (0, 0x0F90),
    "Telnet": (0, 0x0015),
    "ping":   (4, 0),
}
DHCP_HEADER = 240  # Fixed fields and cookie, before the options.
DHCP_SERVER_PORT, DHCP_CLIENT_PORT = 67, 68
DHCP_ANSWER = pack("!HH", DHCP_SERVER_PORT, DHCP_CLIENT_PORT)
# Each option must hold the address of the VLAN's own gateway.
DHCP_OPTIONS = {3: "gateway", 6: "DNS", 42: "NTP"}
# DHCP cookie, Discover, requested options and end marker.
DHCP_DISCOVER = bytes((
    99, 130, 83, 99, 53, 1, 1,
    55, len(DHCP_OPTIONS), *DHCP_OPTIONS, 255,
))
ARP_REQUEST = pack("!HHBBH", 1, IPV4, 6, 4, 1)
DNS_TYPES = {"udp 53": 1, DNS_AAAA: 28}  # A and AAAA.
NTP_REQUEST = b"#" + bytes(47)  # '#' is 0x23 (version 4, client).


def _checksum(header):
    total = sum(unpack(f"!{len(header) // 2}H", header))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return pack("!H", ~total & 0xFFFF)


def _mac(device):
    # Tagged and untagged probes can share an IP on the same cable.
    # 06 is local and cannot clash with CHR's 02 addresses.
    local = bytes([6, device.tag is not None])
    return local + inet_aton(device.address)


def _frame(device, destination, kind, packet):
    header = destination + _mac(device)
    if device.tag is not None:
        header += pack("!HH", VLAN, device.tag)
    return header + pack("!H", kind) + packet


def _udp_payload(check):
    if check.service == "udp 123":
        return NTP_REQUEST
    if check.service not in DNS_TYPES:
        return b"?"
    # Request marker as ID, recursion desired, one question.
    question = b"??" + pack("!5H", 0x0100, 1, 0, 0, 0)
    # names_yaml() names each gateway after its VLAN.
    for label in (check.target.vlan, *DOMAIN.split(".")):
        question += bytes([len(label)]) + label.encode()
    return question + pack("!xHH", DNS_TYPES[check.service], 1)


def _ipv4(addresses, protocol, identity, reply=False, payload=b"!",
          close=False):
    if protocol == ICMP:
        kind = pack("!Bx", REPLY if reply else ECHO)
        body = kind + _checksum(kind + identity) + identity
    elif protocol == UDP:
        body = identity + pack("!H2x", 8 + len(payload)) + payload
    else:
        # A reset acknowledges the SYN without opening a session.
        flags = RESET | ACK if reply else SYN
        if close:
            flags = RESET  # The SYN used sequence 0, so send 1.
        header = identity + pack(
            "!IIBBH", int(close), int(reply), TCP_HEADER // 4 << 4,
            flags, WINDOW,
        )
        pseudo = addresses + pack("!HH", TCP, TCP_HEADER)
        body = header + _checksum(pseudo + header) + bytes(2)

    return _ip_packet(addresses, protocol, body)


def _ip_packet(addresses, protocol, body):
    length = IP_HEADER + len(body)
    head = pack("!BxH4xBB", IPV4_NO_OPTIONS, length, TTL, protocol)
    return head + _checksum(head + addresses) + addresses + body


def _mac_request(number, device, service):
    kind, client = MAC_REQUESTS[service]
    # Version 1, packet type, MACs, session, client, 10 padding bytes.
    payload = pack(
        "!BB6s6sHH10x", 1, kind, _mac(device), device.router_mac,
        number, client,
    )
    addresses = bytes(4) + inet_aton(ROUTER_BY_MAC.address)
    length = 8 + len(payload)
    ports = pack("!HHH", FIRST_PORT + number, MAC_SERVER_PORT, length)
    # CHR ignores a MAC ping without a UDP checksum. Zero means none.
    pseudo = addresses + pack("!HH", UDP, length)
    checksum = _checksum(pseudo + ports + payload)
    checksum = b"\xff\xff" if checksum == bytes(2) else checksum
    packet = _ip_packet(addresses, UDP, ports + checksum + payload)
    return _frame(device, device.router_mac, IPV4, packet)


def _address_request(number, device):
    client = client_mac(device.address)
    # Ethernet client, check number, answer wanted as a broadcast.
    payload = pack(
        "!4BI2xH16x6s202x", 1, 1, 6, 0, number, 0x8000, client
    ) + DHCP_DISCOVER
    ports = pack("!HHH2x", DHCP_CLIENT_PORT, DHCP_SERVER_PORT,
                 8 + len(payload))
    addresses = bytes(4) + inet_aton("255.255.255.255")
    packet = _ip_packet(addresses, UDP, ports + payload)
    return _frame(device, b"\xff" * 6, IPV4, packet)


def request(number, check):
    source, target = check.source, check.target
    if check.service == "address":
        return _address_request(number, source)
    if target is ROUTER_BY_MAC:
        return _mac_request(number, source, check.service)
    destination = source.router_mac
    if target.port and source.vlan == target.vlan:
        destination = _mac(target)
    addresses = inet_aton(source.address) + inet_aton(target.address)
    if check.service == "ping":
        protocol = ICMP
        identity = pack("!H2x", number)
    else:
        protocol_name, destination_port = check.service.split()[:2]
        protocol = {"tcp": TCP, "udp": UDP}[protocol_name]
        source_port = FIRST_PORT + number
        identity = pack("!HH", source_port, int(destination_port))
    packet = _ipv4(addresses, protocol, identity,
                   payload=_udp_payload(check))
    return _frame(source, destination, IPV4, packet)


def _router_served(check, protocol, answer):
    if protocol == TCP:
        return answer[13] == SYN | ACK
    if protocol == ICMP:
        return answer[0] == REPLY
    if check.service == "udp 53":
        # The A record ends the reply with the gateway address.
        return answer.endswith(inet_aton(check.target.address))
    if check.service == DNS_AAAA:
        response_code = answer[11] & 15 if len(answer) > 11 else None
        return response_code == 0  # No error.
    return True


class Network:
    def __init__(self, checks):
        self.checks = checks
        self.devices = {}
        self.violations = {}
        self.required = set()
        for number, check in enumerate(checks):
            d = check.source
            self.devices[d.port, d.tag, inet_aton(d.address)] = d
            if check.allowed:
                self.required.add((number, "reply"))
                if check.target.port:
                    self.required.add((number, "delivery"))
        self.pending = self.required.copy()

    def receive(self, port, frame):
        if len(frame) < 14:
            return
        dest, sender, kind = unpack_from("!6s6sH", frame)
        packet = frame[14:]
        tag = None
        if kind == VLAN and len(packet) >= 4:
            label, kind = unpack_from("!HH", packet)
            tag = label & 0xFFF
            packet = packet[4:]

        if kind == ARP and packet.startswith(ARP_REQUEST):
            return self._answer_arp(port, tag, sender, packet)
        if kind == IPV4 and len(packet) >= IP_HEADER:
            return self._answer_ipv4(port, tag, sender, dest, packet)

    def _answer_arp(self, port, tag, sender, packet):
        asked_ip, asker = packet[24:28], packet[8:18]
        # Only the next hop is on the WAN link.
        host = inet_aton(INTERNET_HOST)
        if asked_ip == host:
            return
        ip = host if asked_ip == inet_aton(WAN_GATEWAY) else asked_ip
        device = self.devices.get((port, tag, ip))
        if device:
            # Opcode 2, then our MAC and IP, then theirs.
            reply = packet[:7] + b"\x02" + _mac(device) + asked_ip
            return _frame(device, sender, ARP, reply + asker)

    def _record_mac_reply(self, ports, sender, arrival):
        # Sessions swap ports. Ping keeps them. Both sums match.
        number = sum(ports) - MAC_SERVER_PORT - FIRST_PORT
        if number not in range(len(self.checks)):
            return
        check = self.checks[number]
        source = check.source
        if sender != source.router_mac:
            return  # A copy of our request flooded to another port.
        if not check.allowed:
            self.violations[number] = "open"
        elif arrival == (source.port, source.tag, _mac(source)):
            self.pending.discard((number, "reply"))

    def _record_offer(self, port, tag, offer):
        if len(offer) < DHCP_HEADER:
            return
        number, address = unpack_from("!4xI8x4s", offer)
        if number not in range(len(self.checks)):
            return
        check = self.checks[number]
        if (port, tag) != (check.source.port, check.source.tag):
            return  # The switch copies a broadcast to every port.
        fault = f"got {inet_ntoa(address)}"
        if check.offer_range:
            first, last = map(inet_aton, check.offer_range)
            router = inet_aton(check.target.address)
            options = offer[DHCP_HEADER:]
            wrong = [name for code, name in DHCP_OPTIONS.items()
                     if bytes((code, 4)) + router not in options]
            if wrong:
                fault += f" with wrong {', '.join(wrong)}"
            elif first <= address <= last:
                self.pending.discard((number, "reply"))
                return
        self.violations[number] = fault

    def _answer_ipv4(self, port, tag, sender, destination, packet):
        version, length, protocol, source_ip, target_ip = unpack_from(
            "!BxH5xB2x4s4s", packet
        )
        body = packet[IP_HEADER:length]
        if len(body) < 8 or version != IPV4_NO_OPTIONS:
            return
        if protocol == UDP and body[:4] == DHCP_ANSWER:
            return self._record_offer(port, tag, body[8:])
        src, dst = inet_ntoa(source_ip), inet_ntoa(target_ip)
        if protocol == UDP and dst == ROUTER_BY_MAC.address:
            ports = unpack_from("!HH", body)
            if MAC_SERVER_PORT in ports:
                arrival = port, tag, destination
                return self._record_mac_reply(ports, sender, arrival)
        if protocol == ICMP and body[:2] == PORT_UNREACHABLE:
            # Port unreachable quotes the IP header and UDP ports.
            quoted = body[8:]
            if len(quoted) < IP_HEADER + 8 or quoted[9] != UDP:
                return
            source_port, = unpack_from("!H", quoted, IP_HEADER)
            number = source_port - FIRST_PORT
            is_reply = True
        elif protocol == ICMP and body[0] in (ECHO, REPLY):
            number, = unpack_from("!H", body, 4)
            is_reply = body[0] == REPLY
            identity = body[4:8]
            service = "ping"
        else:
            source_port, target_port = unpack_from("!HH", body)
            if protocol == UDP:
                number = target_port - FIRST_PORT
                is_reply = False
                if number in range(len(self.checks)):
                    probe = self.checks[number]
                    pair = probe.target.address, probe.source.address
                    reply = f"udp {source_port}", (src, dst)
                    service = probe.service.removesuffix(" AAAA")
                    is_reply = (service, pair) == reply
                # The request marker excludes unrelated UDP traffic.
                if not is_reply and body[8:9] not in (b"?", b"#"):
                    return
            elif protocol == TCP and len(body) >= TCP_HEADER:
                flags = body[13]
                is_reply = bool(flags & (ACK | RESET))
                if not is_reply and flags != SYN:
                    return
            else:
                return
            client_port = target_port if is_reply else source_port
            number = client_port - FIRST_PORT
            identity = pack("!HH", target_port, source_port)
            name = "tcp" if protocol == TCP else "udp"
            service = f"{name} {target_port}"

        if number not in range(len(self.checks)):
            return
        check = self.checks[number]
        device = self.devices.get((port, tag, target_ip))
        if not check.allowed:
            self.violations[number] = "open"
        elif is_reply:
            if device != check.source or destination != _mac(device):
                return
            router = not check.target.port
            if router and not _router_served(check, protocol, body):
                return
            self.pending.discard((number, "reply"))
            if router and protocol == TCP:
                # Close every session. CHR's DNS can hold only a few.
                addresses = target_ip + source_ip
                reset = _ipv4(addresses, TCP, identity, close=True)
                return _frame(device, sender, IPV4, reset)
        else:
            # A port forward can change both the destination and
            # service.
            # A later correct copy cannot undo a wrong delivery.
            fault = delivery_error(check, (src, dst, service))
            if fault:
                self.violations[number] = fault
                return
            target = check.target
            if (port, tag) != (target.port, target.tag):
                return  # Ignore copies flooded to another link.
            if destination == _mac(target):
                self.pending.discard((number, "delivery"))
        # Replies stop here. Only requests need identity and service.
        if is_reply:
            return

        if device and destination == _mac(device):
            addresses = target_ip + source_ip
            answer = _ipv4(addresses, protocol, identity, reply=True)
            return _frame(device, sender, IPV4, answer)
