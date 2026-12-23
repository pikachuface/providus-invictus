locals {
  # Load only the VLAN manifests this router uses.
  vlan_directory = "${path.module}/../../vlans"

  vlan_files = {
    for name in keys(local.vlan_roles) :
    name => "${local.vlan_directory}/${name}.yaml"
  }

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
