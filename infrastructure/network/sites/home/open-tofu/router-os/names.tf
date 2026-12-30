locals {
  names_file = "${path.module}/../../names.yaml"
  home_names = yamldecode(file(local.names_file))

  device_addresses = merge([
    for vlan, devices in local.devices : merge(
      { for name, host in devices : "${vlan}/${name}" => host.ip },
      { "${vlan}/gateway" = local.vlan_manifests[vlan].gateway }
    )
  ]...)
}
