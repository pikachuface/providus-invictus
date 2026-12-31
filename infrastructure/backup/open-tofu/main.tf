terraform {
  backend "local" {
    path = "../../../.local/state/open-tofu/backup/terraform.tfstate"
  }
}

locals {
  # Backblaze sets the region per account.
  # A provider lookup would store a token with the master key's rights in state.
  s3_api_url = "https://s3.eu-central-003.backblazeb2.com"
}

resource "b2_bucket" "workstation" {
  bucket_name = "providus-invictus-workstation"
  bucket_type = "allPrivate"

  lifecycle {
    prevent_destroy = true
  }
}

variable "keep_previous_key" {
  type        = bool
  description = "Set true while testing a new key so the old one keeps working."
}

resource "b2_application_key" "restic" {
  for_each = toset(var.keep_previous_key ? ["current", "previous"] : ["current"])

  key_name   = "workstation-restic"
  bucket_ids = [b2_bucket.workstation.bucket_id]
  # Without deleteFiles, a leaked key cannot erase earlier versions.
  capabilities = [
    "listBuckets",
    "listFiles",
    "readFiles",
    "writeFiles",
  ]
}

output "restic_settings" {
  sensitive = true
  value = yamlencode({
    RESTIC_REPOSITORY     = "s3:${local.s3_api_url}/${b2_bucket.workstation.bucket_name}"
    AWS_ACCESS_KEY_ID     = b2_application_key.restic["current"].application_key_id
    AWS_SECRET_ACCESS_KEY = b2_application_key.restic["current"].application_key
  })
}
