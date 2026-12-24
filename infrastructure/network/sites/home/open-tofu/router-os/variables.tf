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

variable "hardware" {
  description = "Omit to use the RB5009UG+S+IN settings."
  type = object({
    factory_names = map(string)
    bridge_mac    = string
  })
  default = null
}

variable "wan_ip_configuration" {
  type = object({
    address_cidr = string
    gateway      = string
  })

  sensitive = true
}
