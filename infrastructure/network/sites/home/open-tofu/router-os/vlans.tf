locals {
  # Load only the VLAN manifests this router uses.
  vlan_directory = "${path.module}/../../vlans"

  vlan_files = {
    for name in keys(local.vlan_roles) :
    name => "${local.vlan_directory}/${name}.yaml"
  }

  # yamldecode keeps only the last entry with a given name.
  manifest_paths = concat(
    values(local.vlan_files), [local.names_file]
  )
  repeated_names = flatten([
    for path in local.manifest_paths : [
      for name, matches in {
        for match in regexall("(?m)^  ([\\w.-]+):", file(path)) :
        match[0] => match...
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

output "unique_names" {
  value = null

  precondition {
    condition     = length(local.repeated_names) == 0
    error_message = <<-ERROR
      Two entries share a name. Rename one:
      ${join("\n", local.repeated_names)}
    ERROR
  }
}
