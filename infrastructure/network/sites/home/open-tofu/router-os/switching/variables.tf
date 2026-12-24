variable "hardware" {
  type = object({
    factory_names = map(string)
    bridge_mac    = string
  })
  nullable = false
  default = {
    factory_names = {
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
    bridge_mac = "38:32:7A:34:90:38"
  }

  validation {
    condition = try(
      toset(keys(var.hardware.factory_names)) ==
      setunion(
        keys(local.bridge_ports),
        local.ports_disabled,
        ["port_1_wan"],
      ),
      false
    )
    error_message = "Assign exactly the RB5009 roles, including SFP+."
  }

  validation {
    condition = try(alltrue([
      for name in var.hardware.factory_names :
      name != "" && name == trimspace(name)
    ]), false)
    error_message = "Supply nonempty factory names without padding."
  }

  validation {
    condition = try(
      length(distinct(values(var.hardware.factory_names))) ==
      length(var.hardware.factory_names),
      false
    )
    error_message = "Each role needs a unique factory name."
  }

  validation {
    # A unicast address has the low bit of its first octet clear.
    condition = (
      can(regex(
        "(?i)^[0-9a-f][02468ace](:[0-9a-f]{2}){5}$",
        var.hardware.bridge_mac
      )) &&
      var.hardware.bridge_mac != "00:00:00:00:00:00"
    )
    error_message = "Use a nonzero unicast bridge MAC with colons."
  }
}

variable "vlan_ids" {
  type = map(number)
}
