# Encrypted lookups need the right time first, so use no names here.
resource "routeros_system_ntp_client" "internet" {
  enabled = true
  servers = ["162.159.200.1", "162.159.200.123"] # Cloudflare
}

resource "routeros_system_ntp_server" "home" {
  enabled         = true
  use_local_clock = false # Never pass on unsynchronised time.
}
