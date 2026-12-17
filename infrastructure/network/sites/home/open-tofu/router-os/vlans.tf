locals {
  # Load only the VLAN manifests this router uses.
  vlan_names = [
    "personal",
    "guests",
    "home-automation",
    "servers",
    "work",
    "trusted",
    "management",
  ]

  vlan_directory = "${path.module}/../../vlans"

  vlan_manifests = {
    for name in local.vlan_names :
    name => yamldecode(file("${local.vlan_directory}/${name}.yaml"))
  }

  vlan_ids = {
    for name, manifest in local.vlan_manifests :
    name => manifest.vlan_id
  }

  # Apply the subnet prefix to the gateway, e.g. 10.10.20.1/24.
  vlan_gateway_cidrs = {
    for name, manifest in local.vlan_manifests :
    name => "${manifest.gateway}/${split("/", manifest.subnet)[1]}"
  }
}
