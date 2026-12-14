locals {
  ports = {
    sfp_1_unused                = "sfp-sfpplus1" # Expansion slot
    port_1_wan                  = "ether1"       # 2.5 Gbps
    port_2_access_point         = "ether2"       # 1 Gbps
    port_3_personal_workstation = "ether3"       # 1 Gbps
    port_4_proxmox_server       = "ether4"       # 1 Gbps
    port_5_unused               = "ether5"       # 1 Gbps
    port_6_unused               = "ether6"       # 1 Gbps
    port_7_unused               = "ether7"       # 1 Gbps
    port_8_work_laptop          = "ether8"       # 1 Gbps
  }

  # Ports in this list will be disabled on the MikroTik.
  ports_disabled = [
    local.ports.sfp_1_unused,
    local.ports.port_5_unused,
    local.ports.port_6_unused,
    local.ports.port_7_unused,
  ]
}

resource "routeros_interface_ethernet" "ports" {
  for_each = local.ports

  factory_name = each.value
  name         = each.key
  disabled     = contains(local.ports_disabled, each.value)
}
