locals {
  # Native manager permissions from the pinned registry, including the child
  # ECS/EKS API calls that the registry's metadata does not enumerate.
  discovery = [
    "ec2:DescribeInstances", "ec2:DescribeTags", "ec2:DescribeVolumes", "ec2:DescribeSnapshots", "ec2:DescribeAddresses",
    "eks:ListClusters", "eks:DescribeCluster", "eks:ListNodegroups", "eks:DescribeNodegroup",
    "ecs:ListClusters", "ecs:DescribeClusters", "ecs:ListServices", "ecs:DescribeServices", "ecs:ListTasks", "ecs:DescribeTasks", "ecs:ListTaskDefinitions", "ecs:DescribeTaskDefinition", "ecs:ListContainerInstances", "ecs:DescribeContainerInstances", "ecs:ListTagsForResource",
    "s3:ListAllMyBuckets",
    "rds:DescribeDBInstances", "rds:DescribeDBClusters", "rds:DescribeDBSnapshots", "rds:DescribeDBClusterSnapshots", "rds:DescribeDBProxies", "rds:DescribeGlobalClusters", "rds:DescribeDBParameterGroups", "rds:DescribeDBClusterParameterGroups", "rds:DescribeDBSubnetGroups", "rds:DescribeEventSubscriptions", "rds:DescribeReservedDBInstances", "rds:DescribeDBShardGroups", "rds:ListTagsForResource",
    "dynamodb:ListTables", "dynamodb:DescribeTable", "dynamodb:ListTagsOfResource",
    "elasticloadbalancing:DescribeLoadBalancers", "elasticloadbalancing:DescribeLoadBalancerAttributes", "elasticloadbalancing:DescribeTags", "elasticloadbalancing:DescribeTargetGroups",
    "tag:GetResources", "cloudtrail:LookupEvents"
  ]
  creator_keys  = ["owner", "CreatedBy"]
  owner_values  = distinct(values(var.identity_map))
  ec2_resources = [for kind in ["instance", "volume", "elastic-ip"] : "arn:aws:ec2:${local.region}:${local.account}:${kind}/*"]
  other_tag_actions = {
    "eks:TagResource"              = ["arn:aws:eks:${local.region}:${local.account}:cluster/*"]
    "ecs:TagResource"              = [for kind in ["service", "task", "task-definition"] : "arn:aws:ecs:${local.region}:${local.account}:${kind}/*"]
    "rds:AddTagsToResource"        = [for kind in ["db", "cluster"] : "arn:aws:rds:${local.region}:${local.account}:${kind}:*"]
    "dynamodb:TagResource"         = ["arn:aws:dynamodb:${local.region}:${local.account}:table/*"]
    "elasticloadbalancing:AddTags" = [for kind in ["loadbalancer", "targetgroup"] : "arn:aws:elasticloadbalancing:${local.region}:${local.account}:${kind}/*"]
  }
}

resource "aws_iam_role_policy" "scanner" {
  name = "inventory-and-evidence"
  role = aws_iam_role.scanner.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.scanner.arn}:*" },
    { Effect = "Allow", Action = local.discovery, Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = local.region } } },
    { Effect = "Allow", Action = ["s3:GetBucketLocation", "s3:GetBucketTagging"], Resource = "arn:aws:s3:::*", Condition = { StringEquals = { "aws:ResourceAccount" = local.account, "aws:RequestedRegion" = local.region } } },
    { Effect = "Allow", Action = "ses:SendEmail", Resource = "arn:aws:ses:${local.region}:${local.account}:identity/${var.sender_email}",
    Condition = { StringEquals = { "ses:FromAddress" = var.sender_email }, "ForAllValues:StringEquals" = { "ses:Recipients" = var.recipient_emails } } }
  ] })
}

resource "aws_iam_role_policy" "owner_write" {
  count = var.enable_owner_tag_write ? 1 : 0
  name  = "guarded-owner-write"
  role  = aws_iam_role.scanner.id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat(
    flatten([for key in local.creator_keys : [for existing in ["absent", "empty"] : {
      Effect = "Allow", Action = "ec2:CreateTags", Resource = local.ec2_resources,
      Condition = {
        StringEquals                = merge({ "aws:RequestedRegion" = local.region, "aws:RequestTag/${key}" = local.owner_values }, existing == "empty" ? { "ec2:ResourceTag/${key}" = "" } : {})
        "ForAllValues:StringEquals" = { "aws:TagKeys" = [key] }
        Null                        = { "aws:RequestTag/${key}" = "false", "ec2:ResourceTag/${key}" = existing == "absent" ? "true" : "false" }
      }
    }]]),
    flatten([for key in local.creator_keys : [for existing in ["absent", "empty"] : {
      Effect = "Allow", Action = "ec2:CreateTags", Resource = "arn:aws:ec2:${local.region}::snapshot/*",
      Condition = {
        StringEquals                = merge({ "aws:RequestedRegion" = local.region, "aws:RequestTag/${key}" = local.owner_values, "ec2:Owner" = local.account }, existing == "empty" ? { "ec2:ResourceTag/${key}" = "" } : {})
        "ForAllValues:StringEquals" = { "aws:TagKeys" = [key] }
        Null                        = { "aws:RequestTag/${key}" = "false", "ec2:ResourceTag/${key}" = existing == "absent" ? "true" : "false" }
      }
    }]]),
    [for key in local.creator_keys : {
      Effect = "Allow", Action = keys(local.other_tag_actions), Resource = flatten(values(local.other_tag_actions)),
      Condition = {
        StringEquals                = { "aws:RequestedRegion" = local.region, "aws:RequestTag/${key}" = local.owner_values }
        "ForAllValues:StringEquals" = { "aws:TagKeys" = [key] }
        Null                        = { "aws:RequestTag/${key}" = "false" }
      }
    }],
    # Custodian uses the Resource Groups Tagging API for RDS and DynamoDB;
    # AWS also requires the resource-specific tagging permissions above.
    [{ Effect = "Allow", Action = "tag:TagResources", Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = local.region } } }]
  ) })
}
