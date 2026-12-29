mock_provider "routeros" {}

variables {
  wan_interface_name = "port_1_wan"
  vlans = {
    for name, vlan in {
      for name in yamldecode(file("tests/vlan-names.yaml")) :
      name => yamldecode(file("../../vlans/${name}.yaml"))
      } : name => {
      interface = "vlan-${name}"
      subnet    = vlan.subnet
      gateway   = vlan.gateway
      devices = {
        for device in try(keys(vlan.devices), []) :
        device => try(vlan.devices[device].ip_address, null)
      }
    }
  }
}

run "firewall" {
  command = plan
  module { source = "./firewall" }

  assert {
    condition = toset([
      for rule in routeros_ip_firewall_filter.replies :
      rule.chain if rule.action == "accept" &&
      rule.connection_state == "established,related"
    ]) == toset(["input", "forward"])
    error_message = <<-ERROR
      Both chains must accept only established and related
      connections in their reply rules.
    ERROR
  }

  assert {
    condition = alltrue([
      for rule in routeros_ip_firewall_filter.accept :
      rule.action == "accept" && rule.connection_state == "new" &&
      contains(
        [for vlan in var.vlans : vlan.interface],
        rule.in_interface
      )
    ])
    error_message = <<-ERROR
      Accept only new connections arriving on a VLAN interface.
      Never accept a new connection from the WAN.
    ERROR
  }

  # Check the match fields we use so new provider metadata
  # cannot make an unconditional drop fail this test.
  assert {
    condition = toset([
      for rule in routeros_ip_firewall_filter.drop :
      rule.chain if rule.action == "drop" &&
      rule.connection_state == null &&
      rule.in_interface == null &&
      rule.src_address == null &&
      rule.out_interface == null &&
      rule.dst_address == null &&
      rule.protocol == null &&
      rule.dst_port == null &&
      rule.icmp_options == null
    ]) == toset(["input", "forward"])
    error_message = "Both chains need an unconditional drop."
  }

  assert {
    condition = alltrue([
      for name in ["guests", "work"] :
      toset([
        for rule in routeros_ip_firewall_filter.accept :
        rule.out_interface if rule.chain == "forward" &&
        rule.in_interface == var.vlans[name].interface
      ]) == toset([var.wan_interface_name])
    ])
    error_message = "Forward Guests and Work only to the internet."
  }

  # Collect ports across rules. A missing protocol or port opens
  # all TCP ports, even if a narrower rule also matches.
  assert {
    condition = toset(flatten([
      for rule in routeros_ip_firewall_filter.accept :
      rule.protocol == "tcp" && rule.dst_port != null ?
      split(",", rule.dst_port) : ["all"]
      if rule.chain == "input" &&
      rule.in_interface == var.vlans.trusted.interface &&
      rule.src_address == var.vlans.trusted.subnet &&
      rule.dst_address == "10.10.99.1" &&
      (rule.protocol == "tcp" || rule.protocol == null)
    ])) == toset(["22", "443", "8291"])
    error_message = <<-ERROR
      Trusted needs exactly TCP ports 22, 443 and 8291 on 10.10.99.1.
    ERROR
  }

  # An omitted protocol or port also matches administration traffic.
  assert {
    condition = alltrue([
      for rule in routeros_ip_firewall_filter.accept :
      rule.protocol == "icmp" || rule.protocol == "udp" || try(
        rule.protocol == "tcp" &&
        can(regex("^[1-9][0-9]*(,[1-9][0-9]*)*$", rule.dst_port)) &&
        length(setintersection(
          split(",", rule.dst_port),
          ["22", "443", "8291"]
        )) == 0,
        false
      )
      if rule.chain == "input" && !(
        rule.in_interface == var.vlans.trusted.interface &&
        rule.src_address == var.vlans.trusted.subnet &&
        rule.dst_address == "10.10.99.1"
      )
    ])
    error_message = <<-ERROR
      Only Trusted to 10.10.99.1 may use TCP 22, 443 or 8291.
      Other input rules need ICMP, UDP or an explicit list of
      other TCP ports without ranges.
    ERROR
  }

  assert {
    condition = alltrue([
      for rule in concat(
        values(routeros_ip_firewall_filter.replies),
        values(routeros_ip_firewall_filter.accept),
        values(routeros_ip_firewall_filter.drop),
        [routeros_ip_firewall_nat.internet],
      ) : rule.disabled == false
    ])
    error_message = "Explicitly enable every filter and NAT rule."
  }

  assert {
    condition     = routeros_ipv6_settings.off.disable_ipv6 == true
    error_message = "Keep IPv6 off until the router has IPv6 rules."
  }
}
