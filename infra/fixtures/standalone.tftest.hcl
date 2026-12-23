mock_provider "aws" {
  mock_data "aws_vpc" {
    defaults = {
      id       = "vpc-0123456789abcdef0"
      owner_id = "123456789012"
      default  = true
    }
  }
  mock_data "aws_subnet" {
    defaults = {
      id                = "subnet-0123456789abcdef0"
      vpc_id            = "vpc-0123456789abcdef0"
      owner_id          = "123456789012"
      availability_zone = "ap-south-1a"
    }
  }
  mock_data "aws_ami" {
    defaults = {
      id = "ami-0123456789abcdef0"
    }
  }
}

run "minimal_fixture_plan" {
  command = plan
  variables {
    account_id          = "123456789012"
    vpc_id              = "vpc-0123456789abcdef0"
    subnet_id           = "subnet-0123456789abcdef0"
    availability_zone   = "ap-south-1a"
    ami_id              = "ami-0123456789abcdef0"
    fixture_owner_email = "owner@example.invalid"
  }
  assert {
    condition     = aws_instance.running.instance_type == "t3.micro" && aws_instance.running.associate_public_ip_address == false && aws_instance.running.monitoring == false && aws_instance.running.credit_specification[0].cpu_credits == "standard"
    error_message = "Only the small standard-credit instance without a public IPv4 address or paid detailed monitoring is allowed."
  }
  assert {
    condition     = aws_instance.running.root_block_device[0].volume_size == 8 && aws_instance.running.root_block_device[0].volume_type == "gp3" && aws_ebs_volume.unattached.size == 8 && aws_ebs_volume.unattached.type == "gp3"
    error_message = "Exactly the two planned 8 GiB gp3 disks are expected."
  }
  assert {
    condition     = length(aws_security_group.fixture.ingress) == 0 && length(aws_security_group.fixture.egress) == 0
    error_message = "The fixture must have no ingress or egress rules."
  }
  assert {
    condition     = nonsensitive(aws_instance.running.tags["owner"]) == "owner@example.invalid" && nonsensitive(aws_instance.running.volume_tags["owner"]) == "owner@example.invalid"
    error_message = "The EC2 and its root volume must explicitly receive the valid test owner."
  }
  assert {
    condition     = !contains(keys(aws_ebs_volume.unattached.tags), "owner") && !contains(keys(aws_eip.unassociated.tags), "owner") && aws_eip.unassociated.domain == "vpc"
    error_message = "The standalone volume and unused address must deliberately omit owner."
  }
}
