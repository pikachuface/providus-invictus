# Masquerade always uses the current WAN address.
# The firewall therefore needs only the interface name.
resource "routeros_ip_firewall_nat" "internet" {
  chain         = "srcnat"
  comment       = "internet"
  action        = "masquerade"
  out_interface = var.wan_interface_name
  disabled      = false
}
