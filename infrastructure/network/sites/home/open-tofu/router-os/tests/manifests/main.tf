# Exercise the root's validation rules without overriding production
# inputs. Each run changes only the specified fields or source files.
variable "fields" {
  default = {}
}

variable "files" {
  default = {}
}

variable "lease_macs" {
  type    = map(string)
  default = {}
}

locals {
  directory = "${path.module}/../../../../vlans"

  leases = {
    for ip, mac in var.lease_macs : ip => {
      ip_address         = ip
      mac_address        = mac
      address_assignment = "dhcp"
    }
  }

  vlan_manifests = {
    for name in keys(local.vlan_roles) : name => {
      for key, value in merge(
        yamldecode(file(
          "${local.directory}/${lookup(var.files, name, name)}.yaml"
        )),
        try(var.fields[name], {}),
        name == "home-automation" && length(local.leases) > 0
        ? { devices = local.leases } : {}
      ) : key => value if value != null
    }
  }
}
