output "vlan_interface_names" {
  value = {
    for name, vlan in routeros_interface_vlan.lan :
    name => vlan.name
  }
}
