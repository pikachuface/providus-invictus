variable "vlans" {
  type = map(object({
    interface = string
    subnet    = string
    gateway   = string
    devices   = map(string)
  }))
}

variable "wan_interface_name" {
  type = string
}
