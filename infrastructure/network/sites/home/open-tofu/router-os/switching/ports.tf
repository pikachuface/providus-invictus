locals {
  # Ports in this list will be disabled on the MikroTik.
  ports_disabled = [
    "sfp_1_unused",
    "port_5_unused",
    "port_6_unused",
    "port_7_unused",
  ]
}

resource "routeros_interface_ethernet" "ports" {
  for_each = var.hardware.factory_names

  factory_name = each.value
  name         = each.key
  disabled     = contains(local.ports_disabled, each.key)
}
