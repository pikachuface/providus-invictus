from unittest import TestCase

from tools.lab.models.chr_interfaces import addresses, identify


MARKER = "abcdef0123456789"
FACTORY_NAMES = {
    "port_1_wan":                  "ether4",
    "port_2_access_point":         "ether9",
    "port_3_personal_workstation": "ether2",
    "port_4_proxmox_server":       "ether3",
    "port_5_unused":               "ether6",
    "port_6_unused":               "ether8",
    "port_7_unused":               "ether5",
    "port_8_work_laptop":          "ether1",
    "sfp_1_unused":                "ether7",
}


class AddressTests(TestCase):
    def test_role_order_and_unique_local_addresses(self):
        assigned = addresses(MARKER)
        self.assertEqual(list(assigned), list(FACTORY_NAMES))
        for role_index, role in enumerate(assigned, start=1):
            with self.subTest(role=role):
                expected = f"02:AB:CD:EF:01:0{role_index}"
                self.assertTrue(assigned[role] == expected)

        second = addresses("0123456789abcdef")
        first = set(assigned.values())
        self.assertTrue(first.isdisjoint(second.values()))

    def test_address_assignment_rejects_invalid_markers(self):
        invalid = (None, MARKER[:-1], MARKER.upper(), MARKER + "\r")

        for marker in invalid:
            with self.assertRaisesRegex(ValueError, "marker"):
                addresses(marker)


class IdentityTests(TestCase):
    def setUp(self):
        self.assigned = addresses(MARKER)
        self.rows = []
        for role, name in FACTORY_NAMES.items():
            mac = self.assigned[role]
            self.rows.append(f"{name},{name},{mac},{mac}")

    def test_match_by_mac_even_when_both_orders_differ(self):
        rows = self.rows[3:] + self.rows[:3]

        names = identify(self.assigned, rows, "ether4")
        self.assertEqual(names, FACTORY_NAMES)

    def test_dhcp_interface_must_match_observed_wan(self):
        for dhcp_interface in (
            "",
            "ether1",
            "ether4 ",
            "ether4\r\nether4",
        ):
            with self.assertRaises(ValueError) as error:
                identify(self.assigned, self.rows, dhcp_interface)
            self.assertEqual(
                str(error.exception),
                "Expected the DHCP client on the observed WAN "
                "interface.",
            )

    def test_missing_extra_or_repeated_row(self):
        for rows in (
            self.rows[:-1],
            self.rows + [self.rows[0]],
            self.rows[:-1] + [self.rows[0]],
        ):
            with self.assertRaises(ValueError):
                identify(self.assigned, rows, "ether4")

    def test_only_unmodified_unique_interfaces_from_this_run(self):
        last = self.rows[-1]
        mac = self.assigned["sfp_1_unused"]
        duplicate = self.assigned["port_2_access_point"]
        other = "02:AA:BB:CC:DD:01"
        invalid = {
            "duplicate name": last.replace("ether7", "ether9"),
            "duplicate MAC": last.replace(mac, duplicate),
            "renamed": last.replace("ether7", "ether1", 1),
            "not Ethernet": last.replace("ether7", "bridge1"),
            "bad index": last.replace("ether7", "ether07"),
            "unknown MAC": last.replace(mac, other),
            "modified MAC": last.replace(mac, other, 1),
            "wrong original": last[:-len(mac)] + other,
            "missing field": last.rsplit(",", 1)[0],
            "extra field": last + ",",
            "padding": last + " ",
        }

        for fault, row in invalid.items():
            with self.subTest(fault=fault):
                rows = self.rows[:-1] + [row]

                with self.assertRaises(ValueError) as error:
                    identify(self.assigned, rows, "ether4")
                self.assertFalse("02:" in str(error.exception))
