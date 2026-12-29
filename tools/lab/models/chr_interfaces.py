"""Match a fresh CHR inventory to this run's synthetic NICs."""

import re


ROLES = (
    "port_1_wan",
    "port_2_access_point",
    "port_3_personal_workstation",
    "port_4_proxmox_server",
    "port_5_unused",
    "port_6_unused",
    "port_7_unused",
    "port_8_work_laptop",
    "sfp_1_unused",
)
MAC_FIRST_OCTET = "02"  # Locally administered unicast
MAC_MARKER_OCTETS = 4
FACTORY_NAMES = {f"ether{i}" for i in range(1, len(ROLES) + 1)}


def addresses(marker):
    if type(marker) is not str or not re.fullmatch(
        "[0-9a-f]{16}", marker
    ):
        raise ValueError("Invalid run marker.")

    marker_bytes = bytes.fromhex(marker)[:MAC_MARKER_OCTETS]
    prefix = MAC_FIRST_OCTET + ":" + marker_bytes.hex(":").upper()
    return {
        role: f"{prefix}:{role_index:02X}"
        for role_index, role in enumerate(ROLES, start=1)
    }


def identify(assigned, rows, dhcp_interface):
    if assigned.keys() != set(ROLES) or len(rows) != len(ROLES):
        raise ValueError("Incomplete CHR inventory.")

    by_mac = {}
    for row in rows:
        fields = row.split(",")
        if len(fields) != 4:
            raise ValueError("Invalid CHR interface row.")
        name, factory, mac, original = fields
        if name != factory or mac != original:
            raise ValueError("Modified CHR interface.")
        if mac in by_mac:
            raise ValueError("Repeated CHR address.")
        by_mac[mac] = factory

    if by_mac.keys() != set(assigned.values()):
        raise ValueError("Unexpected CHR addresses.")
    if set(by_mac.values()) != FACTORY_NAMES:
        raise ValueError("Unexpected CHR factory names.")

    names = {role: by_mac[mac] for role, mac in assigned.items()}
    if dhcp_interface != names["port_1_wan"]:
        raise ValueError(
            "Expected the DHCP client on the observed WAN interface."
        )
    return names
