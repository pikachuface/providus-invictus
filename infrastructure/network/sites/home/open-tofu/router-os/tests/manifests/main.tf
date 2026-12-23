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

  # A file swap changes the input but keeps the expected VLAN role.
  source_files = {
    for name in keys(local.vlan_roles) :
    name => "${lookup(var.files, name, name)}.yaml"
  }

  source_manifests = {
    for name, filename in local.source_files :
    name => yamldecode(file("${local.directory}/${filename}"))
  }

  leases = {
    for ip, mac in var.lease_macs : ip => {
      ip_address         = ip
      mac_address        = mac
      address_assignment = "dhcp"
    }
  }

  lease_overrides = length(local.leases) > 0 ? {
    home-automation = { devices = local.leases }
  } : {}

  # Each field replaces the whole value. Explicit leases take
  # precedence over any devices supplied in fields.
  overridden_manifests = {
    for name, manifest in local.source_manifests : name => merge(
      manifest,
      try(var.fields[name], {}),
      try(local.lease_overrides[name], {})
    )
  }

  # A top-level null removes a field. Keep nested nulls so validation
  # can distinguish a missing range from a null endpoint.
  vlan_manifests = {
    for name, manifest in local.overridden_manifests : name => {
      for key, value in manifest : key => value if value != null
    }
  }
}
