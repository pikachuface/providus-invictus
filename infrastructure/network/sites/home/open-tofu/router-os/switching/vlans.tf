locals {
  bridge  = routeros_interface_bridge.lan.name
  members = routeros_interface_bridge_port.lan

  access_point = local.members["port_2_access_point"].interface
  proxmox      = local.members["port_4_proxmox_server"].interface

  tagged_ports_by_vlan = {
    # Personal
    (var.vlan_ids.personal) = [
      local.bridge,
      local.access_point,
    ]

    # Guest
    (var.vlan_ids.guests) = [
      local.bridge,
      local.access_point,
    ]

    # Home automation
    (var.vlan_ids.home-automation) = [
      local.bridge,
      local.access_point,
      local.proxmox,
    ]

    # Infrastructure
    (var.vlan_ids.servers) = [
      local.bridge,
      local.proxmox,
    ]

    # Work
    (var.vlan_ids.work) = [
      local.bridge,
      local.access_point,
    ]

    # Trusted
    (var.vlan_ids.trusted) = [local.bridge]

    # Management
    (var.vlan_ids.management) = [
      local.bridge,
      local.access_point,
    ]
  }
}

resource "routeros_interface_bridge_vlan" "lan" {
  for_each = local.tagged_ports_by_vlan

  bridge   = local.bridge
  vlan_ids = [each.key]
  tagged   = each.value
}
