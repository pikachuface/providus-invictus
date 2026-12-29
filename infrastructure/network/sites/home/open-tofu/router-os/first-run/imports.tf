# For the first plan only, the lab copies this beside main.tf.
# Import blocks in the root module break the mocked tofu test.
# Each block adopts one object created by console.rsc.

import {
  to = module.switching.routeros_interface_bridge.lan
  id = "name=switch-bridge"
}

import {
  to = module.switching.routeros_interface_bridge_port.lan["port_3_personal_workstation"]
  id = "interface=port_3_personal_workstation"
}

import {
  to = module.routing.routeros_interface_vlan.lan["trusted"]
  id = "name=vlan-trusted"
}

import {
  to = module.routing.routeros_interface_vlan.lan["management"]
  id = "name=vlan-management"
}

import {
  to = module.routing.routeros_ip_address.vlan_gateway["trusted"]
  id = "address=10.10.90.1/24"
}

import {
  to = module.routing.routeros_ip_address.vlan_gateway["management"]
  id = "address=10.10.99.1/24"
}
