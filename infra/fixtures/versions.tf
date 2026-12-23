terraform {
  required_version = "= 1.15.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = {
      poc_id     = var.poc_id
      fixture_id = var.fixture_id
      managed_by = "terraform"
    }
  }
}
