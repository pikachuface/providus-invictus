# Exercise the root's validation rules without overriding production
# inputs. Each run changes only the specified fields or source files.
variable "fields" {
  default = {}
}

variable "files" {
  default = {}
}

locals {
  directory = "${path.module}/../../../../vlans"

  vlan_manifests = {
    for name in keys(local.vlan_roles) : name => {
      for key, value in merge(
        yamldecode(file(
          "${local.directory}/${lookup(var.files, name, name)}.yaml"
        )),
        try(var.fields[name], {})
      ) : key => value if value != null
    }
  }
}
