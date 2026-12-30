locals {
  input = concat(
    [
      # OpenTofu logs in here. Rename with a moved block. Otherwise
      # OpenTofu deletes the rule and recreates it below the drop.
      # An interruption before reordering locks everyone out.
      {
        name         = "administration-from-trusted"
        in_interface = var.vlans.trusted.interface
        src_address  = var.vlans.trusted.subnet
        dst_address  = var.vlans.management.gateway
        protocol     = "tcp"
        dst_port     = "22,443,8291" # SSH, WebFig and REST, WinBox
      },
    ],
    [
      for name, vlan in var.vlans : {
        name         = "ping-from-${name}"
        in_interface = vlan.interface
        src_address  = vlan.subnet
        dst_address  = vlan.gateway
        protocol     = "icmp"
        icmp_options = "8:0" # Echo request
      }
    ]
  )
}
