"""Expand the access table and explain differences by pair."""

import re
from collections import namedtuple
from itertools import chain, product
from socket import inet_aton

from . import access, chr_interfaces


WAN_GATEWAY = "192.0.2.1"
WAN_ADDRESS = "192.0.2.2"
INTERNET_HOST = "198.51.100.7"  # Beyond the default gateway.
PORT_HOSTS = range(201, 209)
DOMAIN = "home.test"
# Only the dead end in services/dns.tf lets RouterOS answer this
# question locally. Otherwise it sends it to the internet.
DNS_AAAA = "udp 53 AAAA"
DIFFERENCE_LIMIT = 5
SERVICE_LIMIT = 6
DEVICE_NAME = re.compile(r"[a-z0-9-]{1,40}")
SERVICE = re.compile(r"(?:tcp|udp) ([1-9][0-9]{0,4})")

# Router addresses have no port, tag or MAC.
Device = namedtuple(
    "Device", "name vlan address port tag router_mac",
    defaults=(None, None, None),
)
Vlan = namedtuple("Vlan", "tag gateway dhcp_range")
Check = namedtuple(
    "Check", "source target service allowed pair offer_range",
    defaults=(None,),
)
# MAC requests and replies both go to the IP broadcast address.
ROUTER_BY_MAC = Device("router by MAC address", None,
                       "255.255.255.255")


def validate(vlans):
    """Refuse an incomplete or ambiguous policy before boot."""
    wrong = set()

    def report(problem, values):
        wrong.update(f"{problem} {value!a}" for value in values)

    def checked(table, value, kind):
        if isinstance(value, kind):
            return value
        wrong.add(f"{table}: {value!a} is not a {kind.__name__}")
        return kind()

    roles = chr_interfaces.ROLES
    active = {r for r in roles if not r.endswith("_unused")}
    report("PORTS lacks", active - access.PORTS.keys())
    report("PORTS: unknown port", access.PORTS.keys() - active)
    covered = set()
    for role, entry in access.PORTS.items():
        if role == "port_1_wan":
            if entry != {"untagged": "internet"}:
                wrong.add(f"PORTS: {role} needs untagged internet")
            continue
        entry = checked("PORTS", entry, dict)
        extra = entry.keys() - {"tagged", "untagged"}
        report(f"PORTS: {role} has unknown field", extra)
        names = checked("PORTS", entry.get("tagged", []), list)
        if "untagged" in entry:
            names = [*names, entry["untagged"]]
        unique = {v for v in names if isinstance(v, str)}
        if not names or len(unique) != len(names):
            wrong.add(f"PORTS: {role} needs distinct VLAN names")
        covered.update(unique)
    report("PORTS lacks", vlans - covered)
    for name in covered - vlans:
        wrong.add(f"PORTS: no input file vlans/{name}.yaml")

    names = set(vlans)
    special = {"internet", "router", "own gateway"}
    reserved = special | {"every VLAN"}
    report("PORTS: reserved VLAN", names & reserved)
    report("MAC_WINBOX_VLAN: unknown VLAN",
           {access.MAC_WINBOX_VLAN} - vlans)
    report("DEVICES: unknown VLAN", access.DEVICES.keys() - vlans)
    for vlan, devices in access.DEVICES.items():
        available = set(range(2, 255)) - set(PORT_HOSTS)
        if vlan == "trusted":
            available.remove(10)  # The lab workstation.
        for name, number in checked("DEVICES", devices, dict).items():
            valid = type(name) is str and DEVICE_NAME.fullmatch(name)
            if not valid:
                wrong.add(f"DEVICES: invalid name {name!a}")
            elif name in names or name in reserved:
                wrong.add(f"DEVICES: name in use {name!a}")
            names.add(name)
            if type(number) is int and number in available:
                available.remove(number)
            else:
                wrong.add(f"DEVICES: unavailable {name}={number!a}")

    unknown = access.ALLOWED.keys() - names - {"every VLAN"}
    report("ALLOWED: unknown source", unknown)
    for row in access.ALLOWED.values():
        row = checked("ALLOWED", row, dict)
        unknown = row.keys() - names - special
        report("ALLOWED: unknown destination", unknown)
        for rules in row.values():
            if rules == access.ANYTHING:
                continue
            for service in checked("ALLOWED", rules, list):
                match = SERVICE.fullmatch(str(service))
                valid = match and int(match[1]) <= 65535
                if service != "ping" and not valid:
                    wrong.add(f"ALLOWED: invalid service {service!a}")

    if wrong:
        entries = ", ".join(sorted(wrong))
        path = "tools/lab/models/access.py"
        raise ValueError(f"{path}: wrong or missing {entries}")


def vlan_settings(text):
    field = r"^ *(vlan_id|gateway|start|end): (\S+)$"
    fields = dict(re.findall(field, text, re.M))
    pool = None
    if "start" in fields:
        pool = fields["start"], fields["end"]
    return Vlan(int(fields["vlan_id"]), fields["gateway"], pool)


def names_yaml(vlans):
    """Name each gateway after its VLAN in a made-up domain."""
    names = "".join(f"  {v}: {v}/gateway\n" for v in sorted(vlans))
    return f"domain: {DOMAIN}\nnames:\n{names}"


# Ignore the tag so sandbox.py can reserve the DHCP client MAC
# before the lab picks a port.
def client_mac(address):
    return b"\x06\x02" + inet_aton(address)


def host_address(gateway, number):
    return gateway.rsplit(".", 1)[0] + f".{number}"


def _services(allowed, ranges):
    services = set()
    for row in allowed.values():
        for rules in row.values():
            if rules != access.ANYTHING:
                services.update(rules)

    observed = {"ping"}
    used = {"tcp": set(), "udp": set()}
    # Observed ports extend coverage. Only the table grants access.
    # An interior port distinguishes a range from a list of its ends.
    for protocol, first, last in ranges:
        used[protocol].update(range(first, last + 1))
        observed.update((f"{protocol} {first}", f"{protocol} {last}"))
        for port in range(first + 1, last):
            service = f"{protocol} {port}"
            if service not in services:
                observed.add(service)
                break

    # Expose rules that accidentally open a whole protocol.
    start = 8080
    for protocol, ports in used.items():
        for port in chain(range(start, 65536), range(1, start)):
            service = f"{protocol} {port}"
            if port not in ports and service not in services:
                observed.add(service)
                break
    return sorted(services | observed)


def _permissions(source, target, allowed, services):
    if source.vlan == "internet":
        return set()
    if target.port:
        if source.vlan == target.vlan:
            return services  # The switch forwards these frames.
        names = {target.name, target.vlan}
    else:
        names = set()
        if target.vlan == "management":
            names.add("router")
        if source.vlan == target.vlan:
            names.add("own gateway")

    permitted = set()
    sources = {source.name, source.vlan, "every VLAN"}
    for name, destination in product(sources, names):
        rule = allowed.get(name, {}).get(destination, ())
        if rule == access.ANYTHING:
            return services
        permitted.update(rule)
    return permitted


def _devices(vlans, ports, bridge_mac, wan_mac):
    members = {vlan: [] for vlan in (*vlans, "internet")}
    visitors = []
    for port, entry in ports.items():
        untagged = entry.get("untagged")
        tagged = entry.get("tagged", [])
        router_mac = wan_mac if untagged == "internet" else bridge_mac
        if untagged == "internet":
            members[untagged].append(Device(
                untagged, untagged, INTERNET_HOST, port, None, wan_mac
            ))
        host = PORT_HOSTS[int(port.split("_")[1]) - 1]
        for vlan, (vlan_id, gateway, _) in vlans.items():
            ip = host_address(gateway, host)
            for tag in (None, vlan_id):
                if tag and vlan == untagged:
                    # The native tag leads to the same network.
                    continue
                d = Device(vlan, vlan, ip, port, tag, router_mac)
                belongs = vlan in tagged if tag else vlan == untagged
                group = members[vlan] if belongs else visitors
                group.append(d)
    return members, visitors


def attempts(vlans, ports, devices, allowed, bridge_mac, wan_mac,
             ranges=(), addresses=()):
    members, visitors = _devices(vlans, ports, bridge_mac, wan_mac)
    router_addresses = {name: v.gateway for name, v in vlans.items()}
    router_addresses["internet"] = WAN_ADDRESS
    routers = {
        vlan: Device(f"router {ip}", vlan, ip)
        for vlan, ip in router_addresses.items()
    }

    for d in visitors:
        kind = "tagged" if d.tag else "untagged"
        pair = f"{d.port} as {d.vlan} {kind} to "
        gateway = routers[d.vlan]
        yield Check(d, gateway, "ping", False, pair + "gateway")
        if d.tag is None and "untagged" in ports[d.port]:
            # The switch admits this frame to the untagged VLAN
            # and may flood it to other ports in that VLAN.
            # Its server may rightly answer an address request.
            continue
        yield Check(d, gateway, "address", False, pair + "gateway")
        for peer in members[d.vlan]:
            if peer.port != d.port:
                yield Check(d, peer, "ping", False, pair + peer.port)
                break

    # A named device sits on the first port that carries its VLAN.
    hosts = [d for group in members.values() for d in group]
    unplayed = set(addresses) - set(router_addresses.values())
    unplayed.difference_update(d.address for d in hosts)
    for vlan, (_, gateway, _) in vlans.items():
        neighbour = members[vlan][0]
        known = {
            host_address(gateway, n): name
            for name, n in devices.get(vlan, {}).items()
        }
        prefix = gateway.rpartition(".")[0]
        for ip in sorted(unplayed):
            subnet, _, host = ip.rpartition(".")
            if subnet == prefix and 0 < int(host) < 255:
                known.setdefault(ip, ip)
        for ip, name in known.items():
            hosts.append(neighbour._replace(name=name, address=ip))

    def label(device):
        if device.port and len(members[device.vlan]) > 1:
            return f"{device.name} on {device.port}"
        return device.name

    services = _services(allowed, ranges)
    # CHR answers few simultaneous sessions. Keep MAC attempts in
    # the source loop so IP checks space them apart. The stable
    # sort in traffic.py keeps this order.
    targets = [*hosts, *routers.values(), ROUTER_BY_MAC]
    for source, target in product(hosts, targets):
        if source.port == target.port and source.vlan == target.vlan:
            continue  # These frames never reach the router.
        pair = f"{label(source)} to {label(target)}"
        if target is ROUTER_BY_MAC:
            trusted = source.vlan == access.MAC_WINBOX_VLAN
            for service in ("WinBox", "Telnet", "ping"):
                permitted = trusted and service == "WinBox"
                yield Check(source, target, service, permitted, pair)
            continue
        grants = _permissions(source, target, allowed, services)
        # A reserved device must get its own address, others one
        # from the range. Without either, expect silence.
        if target is routers[source.vlan]:
            vlan = vlans.get(source.vlan)
            offer_range = vlan.dhcp_range if vlan else None
            if source.name in devices.get(source.vlan, {}):
                offer_range = source.address, source.address
            yield Check(source, target, "address", bool(offer_range),
                        pair, offer_range)

            yield Check(source, target, DNS_AAAA, "udp 53" in grants,
                        pair)
        for service in services:
            permitted = service in grants
            yield Check(source, target, service, permitted, pair)


def delivery_error(check, arrival):
    source, destination, service = arrival
    if not check.target.port or destination != check.target.address:
        return f"to {destination}"
    if service != check.service:
        return f"on {service}"
    outside = check.target.vlan == "internet"
    expected = WAN_ADDRESS if outside else check.source.address
    if source != expected:
        return f"from {source}"


def differences(checks, violations, pending):
    faults = dict.fromkeys((i for i, event in pending), "blocked")
    faults.update(violations)
    if not faults:
        return ""

    groups = {}
    for number, fault in sorted(faults.items()):
        check = checks[number]
        key = check.pair, fault
        groups.setdefault(key, set()).add(check.service)

    services = {c.service for c in checks
                if c.target is not ROUTER_BY_MAC
                and c.service not in ("address", DNS_AAAA)}
    lines = []
    examples = list(groups.items())[:DIFFERENCE_LIMIT]
    for (pair, fault), affected in examples:
        what = ", ".join(sorted(affected)[:SERVICE_LIMIT])
        if affected - {DNS_AAAA} == services:
            what = access.ANYTHING
        elif len(affected) > SERVICE_LIMIT:
            what += f" and {len(affected) - SERVICE_LIMIT} more"
        lines.append(f"{pair} {fault} ({what})")
    unit = "difference" if len(groups) == 1 else "differences"
    return f"{len(groups)} {unit}: " + "; ".join(lines)
