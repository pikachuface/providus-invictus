variable "domain" {
  type = string
}

variable "names" {
  type = map(string)
}

variable "vlans" {
  type = map(object({
    interface = string
    subnet    = string
    gateway   = string

    dhcp_range = optional(object({ start = string, end = string }))

    devices = optional(map(object({
      ip_address         = string
      mac_address        = optional(string)
      address_assignment = string
    })), {})
  }))
}
