locals {
  bridge  = routeros_interface_bridge.lan.name
  members = routeros_interface_bridge_port.lan

  access_point = local.members["port_2_access_point"].interface
  proxmox      = local.members["port_4_proxmox_server"].interface

  tagged_ports_by_vlan = {
    # Personal
    (var.vlans.personal) = [local.bridge]

    # Guest
    (var.vlans.guests) = [
      local.bridge,
      local.access_point,
    ]

    # Home automation
    (var.vlans.home-automation) = [
      local.bridge,
      local.access_point,
      local.proxmox,
    ]

    # Infrastructure
    (var.vlans.servers) = [
      local.bridge,
      local.proxmox,
    ]

    # Work
    (var.vlans.work) = [
      local.bridge,
      local.access_point,
    ]

    # Management
    (var.vlans.management) = [local.bridge]
  }
}

resource "routeros_interface_bridge_vlan" "lan" {
  for_each = local.tagged_ports_by_vlan

  bridge   = local.bridge
  vlan_ids = [each.key]
  tagged   = each.value
}
