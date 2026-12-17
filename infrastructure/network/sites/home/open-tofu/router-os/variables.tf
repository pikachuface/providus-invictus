variable "router_address" {
  type = string
}

variable "router_ca_file" {
  type = string
}

variable "router_username" {
  type      = string
  sensitive = true
}

variable "wan_ip_configuration" {
  type = object({
    address_cidr = string
    gateway      = string
  })

  sensitive = true
}
