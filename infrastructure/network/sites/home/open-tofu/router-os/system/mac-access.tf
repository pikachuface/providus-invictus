# MAC access bypasses the IP firewall. Only Trusted gets MAC WinBox,
# to fix bad rules, and announcements. MAC Telnet, MAC ping, CDP and
# LLDP are off. Removing this module does not restore defaults.
# Everyone loses MAC WinBox until you apply it again.

resource "routeros_interface_list" "trusted" {
  name = "trusted"
}

resource "routeros_interface_list_member" "vlan" {
  list      = routeros_interface_list.trusted.name
  interface = var.trusted_interface
}

resource "routeros_tool_mac_server_winbox" "trusted" {
  # Wait for the member so an interrupted apply cannot lock us out.
  allowed_interface_list = routeros_interface_list_member.vlan.list
}

resource "routeros_tool_mac_server" "off" { # MAC Telnet
  allowed_interface_list = "none"
}

resource "routeros_tool_mac_server_ping" "off" {
  enabled = false
}

resource "routeros_ip_neighbor_discovery_settings" "trusted" {
  discover_interface_list = routeros_interface_list_member.vlan.list
  protocol                = ["mndp"] # This disables CDP and LLDP.
}
