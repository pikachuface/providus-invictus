terraform {
  required_version = ">= 1.13.11"

  required_providers {
    routeros = {
      source  = "terraform-routeros/routeros"
      version = "= 1.99.1"
    }
  }
}
