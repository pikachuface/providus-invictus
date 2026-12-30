resource "routeros_ip_dns_record" "device" {
  for_each = var.names

  type     = "A"
  name     = "${each.key}.${var.domain}"
  address  = each.value
  ttl      = "5m" # By default devices remember it for a day.
  disabled = false
}

# RouterOS would send other questions, such as requests for IPv6
# addresses, to the internet. That exposes local names and costs
# ten seconds when offline. Forwarding to a blackhole route lets
# the router return an empty answer immediately. The A records
# above still answer first.
resource "routeros_ip_dns_record" "dead_end" {
  for_each = toset([
    var.domain,
    "10.10.in-addr.arpa", # Reverse lookups for the home VLANs.
  ])

  type            = "FWD"
  name            = each.key
  match_subdomain = true
  disabled        = false

  forward_to = cidrhost(routeros_ip_route.dead_end.dst_address, 0)
}

resource "routeros_ip_route" "dead_end" {
  dst_address = "203.0.113.53/32" # Reserved for examples.
  gateway     = ""                # The provider insists on it.
  blackhole   = true
  disabled    = false

  lifecycle {
    ignore_changes = [blackhole] # The provider reads it back wrong.
  }
}

# Public names, encrypted through Cloudflare. There is no fallback.
resource "routeros_ip_dns" "resolver" {
  allow_remote_requests = true
  use_doh_server        = "https://1.1.1.1/dns-query"
  verify_doh_cert       = true
}

# RouterOS doesn't know these authorities. Without the one behind
# Cloudflare's certificate all public lookups fail. Name each file
# after the certificate's common name, replacing spaces with "_",
# or every plan replaces the certificate.
# December 2026: SSL.com TLS ECC Root CA 2022. The others are spares.
resource "routeros_system_certificate" "authority" {
  for_each = fileset("${path.module}/authorities", "*.crt")

  name        = trimsuffix(each.key, ".crt")
  common_name = replace(trimsuffix(each.key, ".crt"), "_", " ")
  trusted     = true

  import {
    cert_file_content = file("${path.module}/authorities/${each.key}")
  }
}
