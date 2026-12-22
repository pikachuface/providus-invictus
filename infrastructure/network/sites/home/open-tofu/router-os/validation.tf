locals {
  # WI-0004 binds each filename to a role. Unique IDs alone would
  # still let a file swap put the workstation on Personal.
  vlan_roles = {
    personal        = { id = 10, dynamic = true }
    guests          = { id = 20, dynamic = true }
    home-automation = { id = 30, dynamic = true }
    servers         = { id = 40, dynamic = false }
    work            = { id = 50, dynamic = true }
    trusted         = { id = 90, dynamic = false }
    management      = { id = 99, dynamic = false }
  }

  expected_fields = {
    for name, role in local.vlan_roles : name => {
      vlan_id              = role.id
      subnet               = "10.10.${role.id}.0/24"
      gateway              = "10.10.${role.id}.1"
      dynamic_dhcp_enabled = role.dynamic
    }
  }

  # Only .2 through .254 can belong to a client. An address's index
  # in this list also lets us compare pool boundaries numerically.
  client_addresses = {
    for name, role in local.vlan_roles : name => [
      for host in range(2, 255) : "10.10.${role.id}.${host}"
    ]
  }

  # slice excludes the upper bound. Both DHCP endpoints are in use.
  # Missing, invalid and reversed ranges all yield an empty pool.
  pool_addresses = {
    for name, vlan in local.vlan_manifests : name => try(slice(
      local.client_addresses[name],
      index(local.client_addresses[name], vlan.dhcp_range.start),
      index(local.client_addresses[name], vlan.dhcp_range.end) + 1
    ), [])
  }

  # Never pass a null address to contains. It can leave the result
  # unknown and defer the precondition even on a local manifest.
  devices = {
    for name, vlan in local.vlan_manifests : name => try({
      for key in keys(vlan.devices) : key => {
        ip = coalesce(
          try(tostring(vlan.devices[key].ip_address), null),
          "missing or invalid"
        )
        assignment = try(vlan.devices[key].address_assignment, null)
        mac = coalesce(
          try(tostring(vlan.devices[key].mac_address), null),
          "missing or invalid"
        )
      }
    }, {})
  }

  devices_by_address = {
    for name, devices in local.devices : name => {
      for key, device in devices : device.ip => key...
      if contains(local.client_addresses[name], device.ip)
    }
  }

  # Six reservations still have placeholders. DHCP activation must
  # require verified identities before creating any leases.
  placeholder_mac = "XX:XX:XX:XX:XX:XX"
  mac_pattern     = "(?i)^([0-9a-f]{2}:){5}[0-9a-f]{2}$"

  leases_by_mac = {
    for name, devices in local.devices : name => {
      for key, device in devices : lower(device.mac) => key...
      if device.assignment == "dhcp" &&
      can(regex(local.mac_pattern, device.mac))
    }
  }

  device_errors = {
    for name, devices in local.devices : name => flatten([
      for key, device in devices : compact([
        contains(local.client_addresses[name], device.ip) ? "" :
        "devices.${key}.ip_address needs .2–.254, got ${device.ip}.",

        contains(local.pool_addresses[name], device.ip) ?
        "devices.${key}.ip_address ${device.ip} in dhcp_range." : "",

        device.assignment == "dhcp" || device.assignment == "static"
        ? "" :
        "Set devices.${key}.address_assignment to dhcp or static.",

        device.assignment != "dhcp" ||
        device.mac == local.placeholder_mac ||
        can(regex(local.mac_pattern, device.mac)) ? "" :
        "Set devices.${key}.mac_address for the DHCP reservation.",
      ])
    ])
  }

  # Include only scalar fields in diagnostics, never whole records.
  field_errors = {
    for name, vlan in local.vlan_manifests : name => [
      for field, expected in local.expected_fields[name] :
      format("%s must be %s. Got %s.", field, jsonencode(expected),
        can(tostring(vlan[field])) ? jsonencode(vlan[field]) :
        "a missing or non-scalar value"
      )
      if try(vlan[field], null) != expected
    ]
  }

  range_errors = {
    for name, vlan in local.vlan_manifests : name => compact([
      local.vlan_roles[name].dynamic &&
      length(local.pool_addresses[name]) == 0 ? format(
        "Expected dhcp_range.start <= end within .2–.254. Got %s.",
        join(", ", [
          for field in ["start", "end"] :
          format("%s=%s", field,
            can(tostring(vlan.dhcp_range[field])) ?
            jsonencode(vlan.dhcp_range[field]) : "missing or invalid"
          )
        ])
      ) : "",

      !local.vlan_roles[name].dynamic &&
      contains(try(keys(vlan), []), "dhcp_range")
      ? "Remove dhcp_range when dynamic DHCP is disabled." : "",
    ])
  }

  vlan_errors = {
    for name, vlan in local.vlan_manifests : name => (
      can(keys(vlan)) ? concat(
        local.field_errors[name],
        local.range_errors[name],
        [
          for ip, keys in local.devices_by_address[name] :
          "Duplicate ip_address ${ip} on ${join(", ", keys)}."
          if length(keys) > 1
        ],
        [
          for keys in local.leases_by_mac[name] :
          "Duplicate DHCP mac_address on ${join(", ", keys)}."
          if length(keys) > 1
        ],
        can(keys(try(vlan.devices, {}))) ? [] : [
          "devices must map device names to their settings.",
        ],
        local.device_errors[name]
      ) : ["Provide a readable YAML mapping for this VLAN."]
    )
  }

  manifest_errors = [
    for name, errors in local.vlan_errors :
    <<-ERROR
    File: infrastructure/network/sites/home/vlans/${name}.yaml
    ${join("\n", errors)}
    ERROR
    if length(errors) > 0
  ]
}

# A failed precondition stops validation. A check block only warns.
# A null output keeps the inventory out of root outputs.
output "vlan_validation" {
  value = null

  precondition {
    condition     = length(local.manifest_errors) == 0
    error_message = join("\n", local.manifest_errors)
  }
}
