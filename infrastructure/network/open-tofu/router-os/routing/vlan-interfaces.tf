resource "routeros_interface_vlan" "lan" {
  for_each = var.vlans

  name      = "vlan-${each.key}"
  vlan_id   = each.value
  interface = var.bridge_name
}
