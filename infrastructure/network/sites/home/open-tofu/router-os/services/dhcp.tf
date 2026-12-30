# DHCP needs no firewall rule. On CHR it worked while the input
# chain dropped the requests, so such a rule can't stop it either.

resource "routeros_ip_pool" "dynamic" {
  for_each = {
    for name, vlan in var.vlans :
    name => vlan.dhcp_range if vlan.dhcp_range != null
  }

  name   = "dhcp-${each.key}"
  ranges = ["${each.value.start}-${each.value.end}"]
}

resource "routeros_ip_dhcp_server" "vlan" {
  for_each = var.vlans

  name      = each.key
  interface = each.value.interface
  disabled  = false

  # Without a range only devices with a reservation get an address.
  address_pool = (
    each.value.dhcp_range == null
    ? "static-only"
    : routeros_ip_pool.dynamic[each.key].name
  )

  # The RouterOS default. Left out, every plan wants to remove it.
  dynamic_lease_identifiers = "client-mac,client-id"
}

resource "routeros_ip_dhcp_server_network" "vlan" {
  for_each = var.vlans

  address    = each.value.subnet
  gateway    = each.value.gateway
  domain     = var.domain
  dns_server = [each.value.gateway]
  ntp_server = [each.value.gateway]
}

resource "routeros_ip_dhcp_server_lease" "reserved" {
  for_each = merge([
    for name, vlan in var.vlans : {
      for key, device in vlan.devices :
      "${name}/${key}" =>
      merge(device, { vlan = name, device_name = key })
      if device.address_assignment == "dhcp"
    }
  ]...)

  server      = routeros_ip_dhcp_server.vlan[each.value.vlan].name
  address     = each.value.ip_address
  mac_address = each.value.mac_address
  comment     = each.value.device_name
  disabled    = false
}
