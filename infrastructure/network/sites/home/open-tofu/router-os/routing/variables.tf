variable "vlan_ids" {
  type = map(number)
}

variable "vlan_gateway_cidrs" {
  type = map(string)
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
