run "home_manifests" {
  command = plan
  module { source = "./tests/manifests" }

  assert {
    condition = alltrue([
      for key in [
        "led-strip-bedroom",
        "smart-plug-monitors",
        "3d-printer",
      ] : try(local.devices.home-automation[key].assignment, null)
      == "dhcp"
    ])
    error_message = "Keep the strip, plug and printer on DHCP."
  }
}

run "missing_dynamic_range" {
  command = plan
  module { source = "./tests/manifests" }

  # Leave dynamic DHCP enabled on Guests but remove its range.
  variables {
    fields = {
      guests = { dhcp_range = null }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "null_start" {
  command = plan
  module { source = "./tests/manifests" }

  variables {
    fields = {
      guests = {
        dhcp_range = {
          start = null
          end   = "10.10.20.254"
        }
      }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "null_end" {
  command = plan
  module { source = "./tests/manifests" }

  variables {
    fields = {
      guests = {
        dhcp_range = {
          start = "10.10.20.100"
          end   = null
        }
      }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "malformed_subnet" {
  command = plan
  module { source = "./tests/manifests" }

  variables {
    fields = {
      guests = { subnet = "invalid/24" }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "gateway_outside_subnet" {
  command = plan
  module { source = "./tests/manifests" }

  variables {
    fields = {
      guests = { gateway = "10.10.90.1" }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "duplicate_id" {
  command = plan
  module { source = "./tests/manifests" }

  # Personal already uses VLAN 10.
  variables {
    fields = {
      guests = { vlan_id = 10 }
    }
  }

  expect_failures = [output.vlan_validation]
}

run "swapped_roles" {
  command = plan
  module { source = "./tests/manifests" }

  # Both files are valid and the IDs stay unique after the swap.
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

  # Trusted allows reservations only, even with a valid pool.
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

  # The 3D printer already has a reservation at the pool's start.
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
            mac_address        = "XX:XX:XX:XX:XX:XX"
            address_assignment = "dhcp"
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

run "distinct_lease_macs" {
  command = plan
  module { source = "./tests/manifests" }

  # Give two Home Automation reservations distinct MAC addresses.
  variables {
    lease_macs = {
      "10.10.30.70"  = "02:00:00:00:00:ab"
      "10.10.30.100" = "02:00:00:00:00:AC"
    }
  }
}

run "duplicate_lease_mac" {
  command = plan
  module { source = "./tests/manifests" }

  # Changing the case of the last octet keeps the same MAC.
  variables {
    lease_macs = {
      "10.10.30.70"  = "02:00:00:00:00:ab"
      "10.10.30.100" = "02:00:00:00:00:AB"
    }
  }

  expect_failures = [output.vlan_validation]
}
