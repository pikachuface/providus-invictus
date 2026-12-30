module "switching" {
  source   = "./switching"
  hardware = var.hardware
  vlan_ids = local.vlan_ids
}

module "routing" {
  source               = "./routing"
  vlan_ids             = local.vlan_ids
  vlan_gateway_cidrs   = local.vlan_gateway_cidrs
  bridge_name          = module.switching.bridge_name
  wan_interface_name   = module.switching.wan_interface_name
  wan_ip_configuration = var.wan_ip_configuration
}

module "firewall" {
  source = "./firewall"

  vlans = {
    for name, manifest in local.vlan_manifests : name => {
      interface = module.routing.vlan_interface_names[name]
      subnet    = manifest.subnet
      gateway   = manifest.gateway

      devices = {
        for device in try(keys(manifest.devices), []) :
        device => try(manifest.devices[device].ip_address, null)
      }
    }
  }

  wan_interface_name = module.switching.wan_interface_name
}

module "system" {
  source            = "./system"
  trusted_interface = module.routing.vlan_interface_names["trusted"]
}

module "services" {
  source = "./services"
  domain = local.home_names.domain

  names = {
    for name, device in local.home_names.names :
    name => local.device_addresses[device]
  }

  vlans = {
    for name, manifest in local.vlan_manifests : name => merge(
      manifest,
      { interface = module.routing.vlan_interface_names[name] }
    )
  }
}
