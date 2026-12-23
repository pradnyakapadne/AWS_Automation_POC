# Dedicated IAM role for later owner/region enforcement demonstration.
# The normal deployment and scanner roles are independent.
locals {
  instance_arn = "arn:aws:ec2:${var.region}:${var.account_id}:instance/*"
  volume_arn   = "arn:aws:ec2:${var.region}:${var.account_id}:volume/*"
  address_arn  = "arn:aws:ec2:${var.region}:${var.account_id}:elastic-ip/*"
  owner_checks = [
    { actions = ["ec2:RunInstances"], resources = [local.instance_arn, local.volume_arn] },
    { actions = ["ec2:CreateVolume"], resources = [local.volume_arn] },
    { actions = ["ec2:AllocateAddress"], resources = [local.address_arn] }
  ]
  owner_denies = flatten([for check in local.owner_checks : [
    { Effect = "Deny", Action = check.actions, Resource = check.resources,
    Condition = { Null = { "aws:RequestTag/owner" = "true" } } },
    { Effect = "Deny", Action = check.actions, Resource = check.resources,
    Condition = { StringEquals = { "aws:RequestTag/owner" = "" } } }
  ]])
}
resource "aws_iam_role" "provisioner" {
  name               = "${local.prefix}-provisioner"
  assume_role_policy = local.operator_trust
  depends_on         = [terraform_data.account_boundary]
}
resource "aws_iam_role_policy" "provisioner" {
  role = aws_iam_role.provisioner.id
  name = "regional-owner-create"
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([
    { Effect = "Deny", Action = ["ec2:RunInstances", "ec2:CreateVolume", "ec2:AllocateAddress"],
    Resource = "*", Condition = { StringNotEquals = { "aws:RequestedRegion" = var.region } } },
    { Effect = "Allow", Action = ["ec2:RunInstances", "ec2:CreateVolume", "ec2:AllocateAddress"],
    Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = var.region } } },
    { Effect = "Allow", Action = ["ec2:DescribeInstances", "ec2:DescribeVolumes", "ec2:DescribeAddresses", "ec2:DescribeImages", "ec2:DescribeSubnets", "ec2:DescribeSecurityGroups", "ec2:DescribeAvailabilityZones"],
    Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = var.region } } },
    { Effect = "Allow", Action = "ec2:CreateTags", Resource = [local.instance_arn, local.volume_arn, local.address_arn],
    Condition = { StringEquals = { "ec2:CreateAction" = ["RunInstances", "CreateVolume", "AllocateAddress"] } } }
  ], local.owner_denies) })
}
