provider "routeros" {
  hosturl        = "apis://${var.router_address}:8729"
  ca_certificate = var.router_ca_file
  username       = var.router_username
}
