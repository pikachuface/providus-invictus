module "switching" {
  source = "./switching"
  vlans  = local.vlans
}

module "routing" {
  source               = "./routing"
  vlans                = local.vlans
  bridge_name          = module.switching.bridge_name
  wan_interface_name   = module.switching.wan_interface_name
  wan_ip_configuration = var.wan_ip_configuration
}
