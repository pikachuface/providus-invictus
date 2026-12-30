"""Who may connect to whom, taken from the plan in WI-0004.

Change it together with the rules in
infrastructure/network/sites/home/open-tofu/router-os/firewall/.
The router-os README shows the steps. The same VLAN on two ports
always connects because the switch forwards it. A VLAN name means
its devices, never its gateway. Everything else that isn't listed
must stay closed.
"""

# The VLANs on each router port. List every VLAN and every port
# not named "_unused". "internet" marks the WAN side.
# Unused ports get no cable.
PORTS = {
    "port_1_wan": {"untagged": "internet"},
    "port_2_access_point": {
        "tagged": [
            "personal",
            "guests",
            "home-automation",
            "work",
            "management",
        ],
    },
    "port_3_personal_workstation": {"untagged": "trusted"},
    "port_4_proxmox_server": {
        "untagged": "management",
        "tagged": [
            "home-automation",
            "servers",
        ],
    },
    "port_8_work_laptop": {"untagged": "work"},
}

# The lab reserves an address for each device here. List every
# device a firewall rule names. Keep reserved-device to check a
# reservation beside a DHCP range. These made-up addresses can
# stay the same when the real devices move. Give the last number.
# The VLAN gateway supplies the rest, so a change of subnet works.
# Avoid the DHCP range, 201 to 208 for the port stand-ins and
# Trusted .10 for the lab workstation.
DEVICES = {
    "servers": {"vm-home-assistant": 254},
    "home-automation": {"reserved-device": 99},
}

# The only VLAN that may use WinBox by MAC address, to recover
# from a firewall mistake. Nobody may use Telnet or ping that way.
# The router's choice is trusted_interface in router-os/main.tf.
MAC_WINBOX_VLAN = "trusted"

# Source on the left, destinations inside. A named device also has
# its VLAN's rights. "router" means the Management gateway.
# "internet" can't be a source, so there are no port forwards yet.
# Write ANYTHING or a list of "ping", "tcp 22" or "udp 53".
ANYTHING = "anything"
ALLOWED = {
    # DNS uses TCP for long answers. UDP 123 is the time.
    "every VLAN": {
        "own gateway": ["ping", "udp 53", "tcp 53", "udp 123"],
    },
    "personal":          {"internet": ANYTHING},
    "guests":            {"internet": ANYTHING},
    "home-automation":   {"internet": ANYTHING},
    "servers":           {"internet": ANYTHING},
    "vm-home-assistant": {"home-automation": ANYTHING},
    "work":              {"internet": ANYTHING},
    "management": {
        "internet": [
            "tcp 80",
            "tcp 443",
        ],
    },
    "trusted": {
        "internet":        ANYTHING,
        "personal":        ANYTHING,
        "guests":          ANYTHING,
        "home-automation": ANYTHING,
        "servers":         ANYTHING,
        "work":            ANYTHING,
        "management":      ANYTHING,
        "router": [
            "tcp 22",
            "tcp 443",
            "tcp 8291",
        ],
    },
}
