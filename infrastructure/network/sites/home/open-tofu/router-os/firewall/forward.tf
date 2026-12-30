locals {
  forward = concat(
    [
      for name in [
        "personal",
        "guests",
        "home-automation",
        "servers",
        "work",
      ] :
      {
        name          = "${name}-to-internet"
        in_interface  = var.vlans[name].interface
        src_address   = var.vlans[name].subnet
        out_interface = var.wan_interface_name
      }
    ],
    [
      {
        name          = "home-assistant-to-home-automation"
        in_interface  = var.vlans.servers.interface
        src_address   = var.vlans.servers.devices.vm-home-assistant
        out_interface = var.vlans.home-automation.interface
        dst_address   = var.vlans.home-automation.subnet
      },

      {
        name         = "trusted-to-everywhere"
        in_interface = var.vlans.trusted.interface
        src_address  = var.vlans.trusted.subnet
      },

      {
        name          = "management-to-web"
        in_interface  = var.vlans.management.interface
        src_address   = var.vlans.management.subnet
        out_interface = var.wan_interface_name
        protocol      = "tcp"
        dst_port      = "80,443"
      },
    ]
  )
}
