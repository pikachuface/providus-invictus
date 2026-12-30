mock_provider "routeros" {}

variables {
  router_address  = "192.0.2.1"
  router_ca_file  = "unused.pem"
  router_username = "offline"

  wan_ip_configuration = {
    address_cidr = "192.0.2.2/24"
    gateway      = "192.0.2.1"
  }

  vlan_ids = {
    for name in yamldecode(file("tests/vlan-names.yaml")) :
    name => yamldecode(file("../../vlans/${name}.yaml")).vlan_id
  }

  # Synthetic names carry no assumptions about CHR adapter order.
  hardware = {
    factory_names = {
      sfp_1_unused                = "mock-violet"
      port_1_wan                  = "mock-blue"
      port_2_access_point         = "mock-amber"
      port_3_personal_workstation = "mock-red"
      port_4_proxmox_server       = "mock-green"
      port_5_unused               = "mock-grey"
      port_6_unused               = "mock-yellow"
      port_7_unused               = "mock-orange"
      port_8_work_laptop          = "mock-white"
    }
    bridge_mac = "02:00:00:00:00:AB"
  }
}

run "alternate_home" {
  command = plan

  # The provider rejects reservations with placeholder MACs.
  override_module { target = module.services }

  assert {
    condition = (
      module.switching.bridge_name == "switch-bridge" &&
      module.switching.wan_interface_name == "port_1_wan"
    )
    error_message = "Changing hardware must preserve routing inputs."
  }
}

run "alternate_switching" {
  command = plan
  module { source = "./switching" }

  assert {
    condition = tomap({
      for role, port in routeros_interface_ethernet.ports :
      role => port.factory_name if port.name == role
    }) == tomap(var.hardware.factory_names)
    error_message = "Bind every role to its assigned factory name."
  }

  assert {
    condition = toset([
      for role, port in routeros_interface_ethernet.ports :
      role if port.disabled
      ]) == toset([
      "sfp_1_unused",
      "port_5_unused",
      "port_6_unused",
      "port_7_unused",
    ])
    error_message = "Only the four spare roles should be disabled."
  }

  assert {
    condition = (
      !routeros_interface_bridge.lan.auto_mac &&
      routeros_interface_bridge.lan.admin_mac == "02:00:00:00:00:AB"
    )
    error_message = "Use the supplied fixed bridge MAC."
  }
}

# In a run's variables block, var.hardware reads the switching
# module's default. Change one part of that valid input per run.
run "duplicate_factory_name" {
  command = plan
  module { source = "./switching" }

  # An unused port cannot share the WAN adapter.
  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_7_unused = var.hardware.factory_names.port_1_wan
      })
    })
  }

  expect_failures = [var.hardware]
}

run "missing_sfp_role" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = {
        for role, name in var.hardware.factory_names :
        role => name if role != "sfp_1_unused"
      }
    })
  }

  expect_failures = [var.hardware]
}

run "unexpected_role" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_9_unused = "mock-black"
      })
    })
  }

  expect_failures = [var.hardware]
}

run "wrong_role" {
  command = plan
  module { source = "./switching" }

  # Keep nine distinct assignments but misspell the SFP+ role.
  variables {
    hardware = merge(var.hardware, {
      factory_names = {
        for role, name in var.hardware.factory_names :
        (role == "sfp_1_unused" ? "sfp_2_unused" : role) => name
      }
    })
  }

  expect_failures = [var.hardware]
}

run "empty_factory_name" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_5_unused = ""
      })
    })
  }

  expect_failures = [var.hardware]
}

run "blank_factory_name" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_5_unused = "   "
      })
    })
  }

  expect_failures = [var.hardware]
}

run "padded_factory_name" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_5_unused = " mock-grey "
      })
    })
  }

  expect_failures = [var.hardware]
}

run "null_factory_name" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = merge(var.hardware.factory_names, {
        port_5_unused = null
      })
    })
  }

  expect_failures = [var.hardware]
}

run "null_factory_names" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      factory_names = null
    })
  }

  expect_failures = [var.hardware]
}

run "malformed_bridge_mac" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      bridge_mac = "02:00:00:00:00:GG"
    })
  }

  expect_failures = [var.hardware]
}

run "zero_bridge_mac" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      bridge_mac = "00:00:00:00:00:00"
    })
  }

  expect_failures = [var.hardware]
}

run "multicast_bridge_mac" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      bridge_mac = "03:00:00:00:00:01"
    })
  }

  expect_failures = [var.hardware]
}

run "broadcast_bridge_mac" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      bridge_mac = "FF:FF:FF:FF:FF:FF"
    })
  }

  expect_failures = [var.hardware]
}

run "null_bridge_mac" {
  command = plan
  module { source = "./switching" }

  variables {
    hardware = merge(var.hardware, {
      bridge_mac = null
    })
  }

  expect_failures = [var.hardware]
}
