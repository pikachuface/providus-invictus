mock_provider "routeros" {}

variables {
  wan_ip_configuration = {
    address_cidr = "192.0.2.2/24"
    gateway      = "192.0.2.1"
  }

  vlan_ids = {
    for name in yamldecode(file("tests/vlan-names.yaml")) :
    name => yamldecode(file("../../vlans/${name}.yaml")).vlan_id
  }
}

run "home" {
  command = plan

  # The provider rejects reservations with placeholder MACs.
  override_module { target = module.services }

  variables {
    router_address  = "192.0.2.1"
    router_ca_file  = "unused.pem"
    router_username = "offline"
  }

  assert {
    condition = (
      module.switching.bridge_name == "switch-bridge" &&
      module.switching.wan_interface_name == "port_1_wan"
    )
    error_message = "Routing needs the LAN bridge and WAN on port 1."
  }

  assert {
    condition = (
      toset(keys(local.vlan_ids)) ==
      toset(yamldecode(file("tests/vlan-names.yaml")))
    )
    error_message = "Match tests/vlan-names.yaml to the root VLANs."
  }

  assert {
    condition = local.vlan_gateway_cidrs == {
      for name, id in local.vlan_ids : name => "10.10.${id}.1/24"
    }
    error_message = "Each VLAN needs its own .1 gateway with /24."
  }

  assert {
    condition = alltrue([
      for key, host in {
        personal-workstation = ["trusted", "10.10.90.10", "dhcp"]

        access-point   = ["management", "10.10.99.2", "dhcp"]
        proxmox-server = ["management", "10.10.99.10", "static"]

        vm-identity = ["servers", "10.10.40.10", "static"]
        vm-proxmox-backup-server = [
          "servers",
          "10.10.40.11",
          "static",
        ]
        vm-home-assistant = ["servers", "10.10.40.12", "dhcp"]
        } : [
        local.vlan_manifests[host[0]].devices[key].ip_address,
        local.vlan_manifests[host[0]].devices[key].address_assignment,
      ] == [host[1], host[2]]
    ])
    error_message = "Check WI-0004 host addresses and assignments."
  }
}

# Inspect the actual resources inside switching without exporting
# test data from the module. Use the same seven home manifests.
run "bridge" {
  command = plan
  module { source = "./switching" }

  assert {
    condition = {
      for port in routeros_interface_ethernet.ports :
      port.factory_name => port.name if !port.disabled
      } == {
      ether1 = "port_1_wan"
      ether2 = "port_2_access_point"
      ether3 = "port_3_personal_workstation"
      ether4 = "port_4_proxmox_server"
      ether8 = "port_8_work_laptop"
    }
    error_message = "Check physical port assignments and spare ports."
  }

  assert {
    condition = (
      routeros_interface_ethernet.ports["port_7_unused"].disabled &&
      routeros_interface_ethernet.ports["port_7_unused"].factory_name
      == "ether7"
    )
    error_message = "Keep port_7_unused disabled and bound to ether7."
  }

  assert {
    condition = {
      for role, port in routeros_interface_ethernet.ports :
      role => port.factory_name if port.disabled && port.name == role
      } == {
      sfp_1_unused  = "sfp-sfpplus1"
      port_5_unused = "ether5"
      port_6_unused = "ether6"
      port_7_unused = "ether7"
    }
    error_message = <<-ERROR
      Keep the RB5009 spare ports disabled with their expected
      role names and factory assignments.
    ERROR
  }

  assert {
    condition = (
      !routeros_interface_bridge.lan.auto_mac &&
      routeros_interface_bridge.lan.admin_mac == "38:32:7A:34:90:38"
    )
    error_message = "Keep the fixed RB5009 bridge MAC."
  }

  assert {
    condition = (
      routeros_interface_bridge.lan.vlan_filtering &&
      alltrue([
        for port in routeros_interface_bridge_port.lan :
        port.ingress_filtering && port.bridge == output.bridge_name
      ])
    )
    error_message = "Check VLAN and ingress filtering."
  }

  # The following note predates the switch to tagged AP traffic.
  # Current AP exception only. Replace port 2's PVID check with
  # a tagged-only admission check after the AP transition.
  assert {
    condition = {
      for port in routeros_interface_bridge_port.lan :
      port.interface => port.frame_types
      } == {
      port_2_access_point = "admit-only-vlan-tagged"
      port_3_personal_workstation = (
        "admit-only-untagged-and-priority-tagged"
      )
      port_4_proxmox_server = "admit-all"
      port_8_work_laptop = (
        "admit-only-untagged-and-priority-tagged"
      )
    }
    error_message = "Check LAN ports and frame types. Exclude WAN."
  }

  # Match the numeric type of the omitted PVID in the mock plan.
  # RouterOS may report a default at runtime.
  assert {
    condition = {
      for port in routeros_interface_bridge_port.lan :
      port.interface => tonumber(port.pvid)
      } == {
      port_2_access_point         = tonumber(null)
      port_3_personal_workstation = 90
      port_4_proxmox_server       = 99
      port_8_work_laptop          = 50
    }
    error_message = "Check LAN PVIDs. Leave the AP's PVID unset."
  }

  assert {
    condition = alltrue([
      for entry in routeros_interface_bridge_vlan.lan :
      entry.bridge == output.bridge_name &&
      length(coalesce(entry.untagged, [])) == 0
    ])
    error_message = "Check LAN bridge and explicit untagged ports."
  }

  assert {
    condition = {
      for entry in routeros_interface_bridge_vlan.lan :
      tostring(one(entry.vlan_ids)) => toset(entry.tagged)
      } == {
      "10" = toset(["switch-bridge", "port_2_access_point"])
      "20" = toset(["switch-bridge", "port_2_access_point"])
      "30" = toset([
        "switch-bridge",
        "port_2_access_point",
        "port_4_proxmox_server",
      ])
      "40" = toset(["switch-bridge", "port_4_proxmox_server"])
      "50" = toset(["switch-bridge", "port_2_access_point"])
      "90" = toset(["switch-bridge"])
      "99" = toset(["switch-bridge", "port_2_access_point"])
    }
    error_message = "Check bridge, AP and Proxmox tagged membership."
  }
}

run "routing" {
  command = plan
  module { source = "./routing" }

  variables {
    bridge_name        = "switch-bridge"
    wan_interface_name = "port_1_wan"
    vlan_gateway_cidrs = {
      for name in yamldecode(file("tests/vlan-names.yaml")) :
      name =>
      "${yamldecode(file("../../vlans/${name}.yaml")).gateway}/24"
    }
  }

  assert {
    condition = {
      for name, vlan in routeros_interface_vlan.lan :
      name => tonumber(vlan.vlan_id)
      if vlan.interface == var.bridge_name &&
      vlan.name == "vlan-${name}"
    } == { for name, id in var.vlan_ids : name => id }
    error_message = "Check VLAN names, IDs and parent bridge."
  }

  assert {
    condition = {
      for gateway in routeros_ip_address.vlan_gateway :
      gateway.interface => gateway.address
      } == {
      for name, id in var.vlan_ids :
      "vlan-${name}" => "10.10.${id}.1/24"
    }
    error_message = "Each VLAN interface needs its own .1/24 address."
  }
}

run "mac_access" {
  command = plan
  module { source = "./system" }
  variables { trusted_interface = "vlan-recovery" }

  assert {
    condition = (
      routeros_interface_list_member.vlan.list ==
      routeros_interface_list.trusted.name &&
      routeros_interface_list_member.vlan.interface ==
      var.trusted_interface
    )
    error_message = "The list needs the supplied interface."
  }

  assert {
    condition = (
      routeros_tool_mac_server_winbox.trusted.allowed_interface_list
      == routeros_interface_list.trusted.name &&
      routeros_tool_mac_server.off.allowed_interface_list == "none" &&
      !routeros_tool_mac_server_ping.off.enabled &&
      routeros_ip_neighbor_discovery_settings.trusted
      .discover_interface_list ==
      routeros_interface_list.trusted.name &&
      toset(routeros_ip_neighbor_discovery_settings.trusted.protocol)
      == toset(["mndp"])
    )
    error_message = "Allow only MAC WinBox and MNDP on Trusted."
  }
}

run "services" {
  command = plan
  module { source = "./services" }

  variables {
    domain = "home.test"
    names  = { printer = "10.0.2.9" }

    vlans = {
      for name, id in { open = 1, closed = 2 } : name => {
        interface            = "vlan-${name}"
        subnet               = "10.0.${id}.0/24"
        gateway              = "10.0.${id}.1"
        dhcp_range = name == "open" ? {
          start = "10.0.1.100"
          end   = "10.0.1.199"
        } : null
        devices = {
          host = {
            ip_address         = "10.0.${id}.8"
            address_assignment = "static"
          }
          printer = {
            ip_address         = "10.0.${id}.9"
            mac_address        = "02:00:00:00:00:0${id}"
            address_assignment = "dhcp"
          }
        }
      }
    }
  }

  assert {
    condition = {
      for pool in routeros_ip_pool.dynamic : pool.name => pool.ranges
    } == { dhcp-open = tolist(["10.0.1.100-10.0.1.199"]) }
    error_message = "Each dynamic VLAN needs exactly its own range."
  }

  assert {
    condition = {
      for server in routeros_ip_dhcp_server.vlan :
      server.interface => server.address_pool if !server.disabled
    } == { vlan-open = "dhcp-open", vlan-closed = "static-only" }
    error_message = "Give a pool only to VLANs with a range."
  }

  assert {
    condition = {
      for net in routeros_ip_dhcp_server_network.vlan :
      net.address => net.gateway
      if net.dns_server == tolist([net.gateway]) &&
      net.ntp_server == tolist([net.gateway]) &&
      net.domain == var.domain
    } == { for v in var.vlans : v.subnet => v.gateway }
    error_message = "Offer each gateway as router, DNS and NTP."
  }

  assert {
    condition = [
      for lease in routeros_ip_dhcp_server_lease.reserved : [
        lease.server, lease.address, lease.mac_address, lease.comment,
      ] if !lease.disabled
      ] == [
      ["closed", "10.0.2.9", "02:00:00:00:00:02", "printer"],
      ["open", "10.0.1.9", "02:00:00:00:00:01", "printer"],
    ]
    error_message = "Bind each reservation to its VLAN and device."
  }

  assert {
    condition = {
      for record in routeros_ip_dns_record.device :
      record.name => record.address if record.type == "A"
    } == { "printer.home.test" = "10.0.2.9" }
    error_message = "Each name needs the address of its device."
  }

  assert {
    condition = (
      startswith(routeros_ip_dns.resolver.use_doh_server, "https:") &&
      routeros_ip_dns.resolver.verify_doh_cert &&
      try(length(routeros_ip_dns.resolver.servers), 0) == 0
    )
    error_message = "Require verified DNS over HTTPS."
  }
}
