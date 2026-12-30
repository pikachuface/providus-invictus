locals {
  # Load only the VLAN manifests this router uses.
  vlan_directory = "${path.module}/../../vlans"

  vlan_files = {
    for name in keys(local.vlan_roles) :
    name => "${local.vlan_directory}/${name}.yaml"
  }

  # yamldecode keeps only the last device with a given name.
  repeated_names = flatten([
    for path in values(local.vlan_files) : [
      for name, matches in {
        for match in regexall(
          "(?m)^  ([\\w-]+):[ \\t\\r]*(?:#.*)?$", file(path)
        ) : match[0] => match...
      } : "${name} in ${basename(path)}" if length(matches) > 1
    ]
  ])

  vlan_manifests = {
    for name, path in local.vlan_files :
    name => yamldecode(file(path))
  }

  vlan_ids = {
    for name, manifest in local.vlan_manifests :
    name => try(tonumber(manifest.vlan_id), null)
  }

  # Apply the subnet prefix to the gateway, e.g. 10.10.20.1/24.
  vlan_gateway_cidrs = {
    for name, manifest in local.vlan_manifests :
    name => try(
      "${manifest.gateway}/${split("/", manifest.subnet)[1]}",
      null
    )
  }
}

output "device_names" {
  value = null

  precondition {
    condition     = length(local.repeated_names) == 0
    error_message = <<-ERROR
      Two devices share a name. Rename one:
      ${join("\n", local.repeated_names)}
    ERROR
  }
}
