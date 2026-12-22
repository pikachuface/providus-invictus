run "home_manifests" {
  command = plan
  module { source = "./tests/manifests" }
}

run "missing_dynamic_range" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = { guests = { dhcp_range = null } }
  }
  expect_failures = [output.vlan_validation]
}

run "null_start" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      guests = { dhcp_range = { start = null, end = "10.10.20.254" } }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "null_end" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      guests = { dhcp_range = { start = "10.10.20.100", end = null } }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "malformed_subnet" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = { guests = { subnet = "invalid/24" } }
  }
  expect_failures = [output.vlan_validation]
}

run "gateway_outside_subnet" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = { guests = { gateway = "10.10.90.1" } }
  }
  expect_failures = [output.vlan_validation]
}

run "duplicate_id" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = { guests = { vlan_id = 10 } }
  }
  expect_failures = [output.vlan_validation]
}

run "swapped_roles" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    files = {
      trusted  = "personal"
      personal = "trusted"
    }
  }
  expect_failures = [output.vlan_validation]
}

run "reversed_pool" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      work = {
        dhcp_range = {
          start = "10.10.50.101"
          end   = "10.10.50.99"
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "pool_includes_gateway" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      work = {
        dhcp_range = {
          start = "10.10.50.1"
          end   = "10.10.50.99"
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "reservations_only" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      trusted = {
        dynamic_dhcp_enabled = true
        dhcp_range = {
          start = "10.10.90.100"
          end   = "10.10.90.254"
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "pool_overlaps_reservation" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      home-automation = {
        dhcp_range = {
          start = "10.10.30.160"
          end   = "10.10.30.254"
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "duplicate_device_address" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      servers = {
        devices = {
          first = {
            ip_address         = "10.10.40.10"
            address_assignment = "static"
          }
          second = {
            ip_address         = "10.10.40.10"
            address_assignment = "static"
          }
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "reservation_without_mac" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      personal = {
        devices = {
          phone = {
            ip_address         = "10.10.10.20"
            address_assignment = "dhcp"
          }
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "null_device_address" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      home-automation = {
        devices = {
          smart-plug-monitors = {
            ip_address         = null
            address_assignment = "dhcp"
            mac_address        = "XX:XX:XX:XX:XX:XX"
          }
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "null_assignment" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      management = {
        devices = {
          proxmox-server = {
            ip_address         = "10.10.99.10"
            address_assignment = null
          }
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}

run "duplicate_lease_mac" {
  command = plan
  module { source = "./tests/manifests" }
  variables {
    fields = {
      home-automation = {
        devices = {
          first = {
            ip_address         = "10.10.30.70"
            mac_address        = "02:00:00:00:00:ab"
            address_assignment = "dhcp"
          }
          second = {
            ip_address         = "10.10.30.100"
            mac_address        = "02:00:00:00:00:AB"
            address_assignment = "dhcp"
          }
        }
      }
    }
  }
  expect_failures = [output.vlan_validation]
}
