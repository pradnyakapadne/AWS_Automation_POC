terraform {
  required_version = "= 1.15.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "= 6.75.0"
    }
  }
  backend "s3" {}
}

provider "aws" {
  region              = local.region
  allowed_account_ids = [var.account_id]
  default_tags {
    tags = { poc_id = "custodian-poc", managed_by = "terraform" }
  }
}
