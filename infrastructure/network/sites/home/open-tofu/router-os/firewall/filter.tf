locals {
  chains = {
    input   = local.input
    forward = local.forward
  }
}

# Set disabled explicitly so OpenTofu notices a rule that someone
# switched off by hand.
resource "routeros_ip_firewall_filter" "replies" {
  for_each = local.chains

  chain            = each.key
  comment          = "${each.key}-replies"
  action           = "accept"
  connection_state = "established,related"
  disabled         = false
}

resource "routeros_ip_firewall_filter" "accept" {
  for_each = merge([
    for chain, rules in local.chains : {
      for rule in rules :
      "${chain}-${rule.name}" => {
        chain = chain
        rule  = rule
      }
    }
  ]...)

  chain            = each.value.chain
  comment          = each.key
  action           = "accept"
  connection_state = "new"
  disabled         = false

  in_interface  = each.value.rule.in_interface
  src_address   = each.value.rule.src_address
  out_interface = try(each.value.rule.out_interface, null)
  dst_address   = try(each.value.rule.dst_address, null)
  protocol      = try(each.value.rule.protocol, null)
  dst_port      = try(each.value.rule.dst_port, null)
  icmp_options  = try(each.value.rule.icmp_options, null)

  # With try, a misspelled field means no limit. Check that
  # every field in the entry reaches the rule.
  lifecycle {
    postcondition {
      condition = alltrue([
        for field, value in each.value.rule :
        try(trimspace(value) != "", false) &&
        (
          field == "name" ||
          try(self[field] == tostring(value), false)
        )
      ])
      error_message = <<-ERROR
        Check the fields of ${each.key}. One is misspelled, empty,
        unused in filter.tf or in a format RouterOS changes
        when it stores the rule.
      ERROR
    }
  }
}

resource "routeros_ip_firewall_filter" "drop" {
  for_each = local.chains

  chain    = each.key
  comment  = "${each.key}-drop"
  action   = "drop"
  disabled = false

  # On the first apply, create the login rule before the drop
  # so an interrupted apply leaves OpenTofu able to reconnect.
  depends_on = [
    routeros_ip_firewall_filter.replies,
    routeros_ip_firewall_filter.accept,
  ]
}

# RouterOS takes the first match. The accept rules match only new
# connections, so their relative order does not matter. Invalid
# packets reach the drop.
resource "routeros_move_items" "filter" {
  resource_path = "/ip/firewall/filter"
  sequence = flatten([
    for chain in ["input", "forward"] : [
      routeros_ip_firewall_filter.replies[chain].id,
      [
        for rule in routeros_ip_firewall_filter.accept :
        rule.id if rule.chain == chain
      ],
      routeros_ip_firewall_filter.drop[chain].id,
    ]
  ])
}
