resource "routeros_interface_bridge" "lan" {
  name           = "switch-bridge"
  auto_mac       = false
  admin_mac      = "38:32:7A:34:90:38"
  vlan_filtering = true
}

locals {
  bridge_ports = {
    port_2_access_point = {
      vlan_for_untagged_traffic = var.vlan_ids.personal # Personal
      frame_types               = "admit-all"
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
