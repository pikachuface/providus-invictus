variable "vlans" {
  type = map(number)
}

variable "bridge_name" {
  type = string
}

variable "wan_interface_name" {
  type = string
}

variable "wan_ip_configuration" {
  type = object({
    address_cidr = string
    gateway      = string
  })

  sensitive = true
}
