provider "routeros" {
  # https:// selects REST over www-ssl. With the binary API
  # (apis://) the provider can lose a reply and wait forever.
  # See "Why REST?" in README.md.
  hosturl        = "https://${var.router_address}"
  ca_certificate = var.router_ca_file
  username       = var.router_username
}
