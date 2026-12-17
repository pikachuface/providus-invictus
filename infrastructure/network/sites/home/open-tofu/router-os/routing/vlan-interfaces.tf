resource "routeros_interface_vlan" "lan" {
  for_each = var.vlan_ids

  name      = "vlan-${each.key}"
  vlan_id   = each.value
  interface = var.bridge_name
}
