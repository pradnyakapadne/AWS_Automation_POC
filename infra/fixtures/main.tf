# The fixture stack is separate from the governance stacks. Its resources
# are created and later cleaned up only with their own explicit approval.
locals {
  prefix = "${var.poc_id}-${var.fixture_id}"
}

# Pin the previously checked AMI and subnet. These lookups are read-only.
data "aws_vpc" "selected" {
  id = var.vpc_id
}
data "aws_subnet" "selected" {
  id = var.subnet_id
}
data "aws_ami" "selected" {
  owners = ["amazon"]
  filter {
    name   = "image-id"
    values = [var.ami_id]
  }
  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }
}

resource "terraform_data" "boundary" {
  lifecycle {
    precondition {
      condition     = data.aws_vpc.selected.owner_id == var.account_id && data.aws_vpc.selected.default
      error_message = "Use the existing default VPC owned by the approved account."
    }
    precondition {
      condition     = data.aws_subnet.selected.owner_id == var.account_id && data.aws_subnet.selected.vpc_id == var.vpc_id && data.aws_subnet.selected.availability_zone == var.availability_zone
      error_message = "The existing subnet must be in the approved VPC and availability zone."
    }
    precondition {
      condition     = data.aws_ami.selected.id == var.ami_id
      error_message = "The reviewed Amazon Linux AMI must match the pinned ID."
    }
  }
}

# A dedicated group prevents inbound access and outbound traffic from the
# fixture. No existing VPC/subnet/group rules are changed.
resource "aws_security_group" "fixture" {
  name        = "${local.prefix}-sg"
  description = "Isolated Cloud Custodian fixture without ingress or egress"
  vpc_id      = var.vpc_id
  ingress     = []
  egress      = []
  tags = {
    Name = "${local.prefix}-sg"
  }
  depends_on = [terraform_data.boundary]
}

resource "aws_instance" "running" {
  ami                         = var.ami_id
  instance_type               = "t3.micro"
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.fixture.id]
  associate_public_ip_address = false
  monitoring                  = false
  tenancy                     = "default"

  credit_specification {
    cpu_credits = "standard"
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 8
    iops                  = 3000
    throughput            = 125
    encrypted             = true
    delete_on_termination = true
  }
  tags = {
    Name  = "${local.prefix}-running"
    owner = var.fixture_owner_email
  }
  # Explicit create-time root-volume tags. Supply only this volume tag
  # mechanism so a later approved owner change can be preserved.
  volume_tags = {
    Name       = "${local.prefix}-root"
    owner      = var.fixture_owner_email
    poc_id     = var.poc_id
    fixture_id = var.fixture_id
    managed_by = "terraform"
  }
  lifecycle {
    ignore_changes = [tags["owner"], volume_tags["owner"]]
  }
  depends_on = [terraform_data.boundary]
}

# Deliberately omit owner for the missing-owner and unattached checks.
resource "aws_ebs_volume" "unattached" {
  availability_zone = var.availability_zone
  size              = 8
  type              = "gp3"
  iops              = 3000
  throughput        = 125
  encrypted         = true
  tags = {
    Name = "${local.prefix}-unattached"
  }
  lifecycle {
    ignore_changes = [tags["owner"]]
  }
  depends_on = [terraform_data.boundary]
}

# Reserve one public IPv4 address only. No association and no automatic
# release by the governance engine.
resource "aws_eip" "unassociated" {
  domain = "vpc"
  tags = {
    Name = "${local.prefix}-unassociated"
  }
  lifecycle {
    ignore_changes = [tags["owner"]]
  }
  depends_on = [terraform_data.boundary]
}
