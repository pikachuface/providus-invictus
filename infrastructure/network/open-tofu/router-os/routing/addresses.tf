resource "routeros_ip_address" "vlan_gateway" {
  for_each = routeros_interface_vlan.lan

  address   = "10.10.${each.value.vlan_id}.1/24"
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
