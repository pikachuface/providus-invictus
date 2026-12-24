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
