output "bridge_name" {
  value = routeros_interface_bridge.lan.name
}

output "wan_interface_name" {
  value = routeros_interface_ethernet.ports["port_1_wan"].name
}
