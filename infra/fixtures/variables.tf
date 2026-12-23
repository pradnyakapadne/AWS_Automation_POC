variable "account_id" {
  type = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id)) && var.account_id != "000000000000"
    error_message = "Supply the approved standalone AWS account ID."
  }
}
variable "region" {
  type    = string
  default = "ap-south-1"
  validation {
    condition     = var.region == "ap-south-1"
    error_message = "Only Mumbai is in the approved POC scope."
  }
}
variable "poc_id" {
  type    = string
  default = "custodian-poc"
  validation {
    condition     = var.poc_id == "custodian-poc"
    error_message = "Use the existing Cloud Custodian POC identifier."
  }
}
variable "fixture_id" {
  type    = string
  default = "fixture-01"
  validation {
    condition     = var.fixture_id == "fixture-01"
    error_message = "This module is limited to the first minimal fixture group."
  }
}
variable "vpc_id" {
  type = string
  validation {
    condition     = can(regex("^vpc-[0-9a-f]+$", var.vpc_id))
    error_message = "Specify the verified existing default VPC."
  }
}
variable "subnet_id" {
  type = string
  validation {
    condition     = can(regex("^subnet-[0-9a-f]+$", var.subnet_id))
    error_message = "Specify a verified existing default subnet."
  }
}
variable "availability_zone" {
  type = string
  validation {
    condition     = can(regex("^ap-south-1[a-z]$", var.availability_zone))
    error_message = "Specify the selected Mumbai availability zone."
  }
}
variable "ami_id" {
  type = string
  validation {
    condition     = can(regex("^ami-[0-9a-f]+$", var.ami_id))
    error_message = "Specify the checked Amazon Linux 2023 x86_64 AMI ID."
  }
}
variable "fixture_owner_email" {
  type      = string
  sensitive = true
  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.fixture_owner_email))
    error_message = "Supply the approved create-time owner for the EC2 and root volume."
  }
}
