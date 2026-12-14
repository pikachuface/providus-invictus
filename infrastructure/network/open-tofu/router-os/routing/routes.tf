resource "routeros_ip_route" "default_ipv4" {
  dst_address = "0.0.0.0/0"
  gateway     = var.wan_ip_configuration.gateway
}
