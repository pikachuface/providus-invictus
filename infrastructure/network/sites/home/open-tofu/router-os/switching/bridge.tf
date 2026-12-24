resource "routeros_interface_bridge" "lan" {
  name           = "switch-bridge"
  auto_mac       = false
  admin_mac      = var.hardware.bridge_mac
  vlan_filtering = true
}

locals {
  bridge_ports = {
    port_2_access_point = {
      # Personal now requires a tag like every other AP VLAN.
      vlan_for_untagged_traffic = null
      frame_types               = "admit-only-vlan-tagged"
    }

    port_3_personal_workstation = {
      vlan_for_untagged_traffic = var.vlan_ids.trusted # Trusted

      frame_types = "admit-only-untagged-and-priority-tagged"
    }

    port_4_proxmox_server = {
      vlan_for_untagged_traffic = var.vlan_ids.management # Management
      frame_types               = "admit-all"
    }

    port_8_work_laptop = {
      vlan_for_untagged_traffic = var.vlan_ids.work # Work

      frame_types = "admit-only-untagged-and-priority-tagged"
    }
  }
}

resource "routeros_interface_bridge_port" "lan" {
  for_each = local.bridge_ports

  bridge            = routeros_interface_bridge.lan.name
  interface         = routeros_interface_ethernet.ports[each.key].name
  pvid              = each.value.vlan_for_untagged_traffic
  frame_types       = each.value.frame_types
  ingress_filtering = true
}
