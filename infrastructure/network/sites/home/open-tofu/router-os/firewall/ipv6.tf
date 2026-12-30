# There are no IPv6 rules. With IPv6 on, the router answered
# login requests on link-local addresses even from Guests
# and the WAN.
resource "routeros_ipv6_settings" "off" {
  disable_ipv6 = true
}
