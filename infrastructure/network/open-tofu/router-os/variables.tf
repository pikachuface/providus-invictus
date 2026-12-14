variable "wan_ip_configuration" {
  type = object({
    address_cidr = string
    gateway      = string
  })

  sensitive = true
}
