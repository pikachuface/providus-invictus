locals {
  # Every device may use these on its own gateway.
  gateway_services = {
    # Echo request
    ping    = { protocol = "icmp", icmp_options = "8:0" }
    dns-udp = { protocol = "udp", dst_port = "53" }
    dns-tcp = { protocol = "tcp", dst_port = "53" } # Long answers
    time    = { protocol = "udp", dst_port = "123" }
  }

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
    flatten([
      for name, vlan in var.vlans : [
        for service, match in local.gateway_services : merge(match, {
          name         = "${service}-from-${name}"
          in_interface = vlan.interface
          src_address  = vlan.subnet
          dst_address  = vlan.gateway
        })
      ]
    ])
  )
}
