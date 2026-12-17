resource "routeros_ip_address" "vlan_gateway" {
  for_each = routeros_interface_vlan.lan

  address   = var.vlan_gateway_cidrs[each.key]
  interface = each.value.name
}

resource "routeros_ip_address" "wan" {
  address   = var.wan_ip_configuration.address_cidr
  interface = var.wan_interface_name
}

resource "routeros_ip_dhcp_client" "wan" {
  interface = var.wan_interface_name
  disabled  = true
}
