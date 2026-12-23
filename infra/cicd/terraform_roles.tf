locals {
  state_objects = [for stack in ["common", "engine"] : "${aws_s3_bucket.state.arn}/state/${stack}.tfstate"]
  lock_objects  = [for object in local.state_objects : "${object}.tflock"]
  config_objects = [for stack in ["common", "engine"] :
    "${aws_s3_bucket.state.arn}/config/${stack}.tfvars.json"
  ]
  plan_objects = "${aws_s3_bucket.state.arn}/plans/*"
  managed_roles = [for suffix in ["reporter", "policy-publisher", "provisioner", "scanner", "eod-workflow", "scheduler"] :
    "arn:aws:iam::${var.account_id}:role/${local.poc}-${suffix}"
  ]
  tf_read = [
    { Effect = "Allow", Action = ["s3:GetBucketLocation", "s3:GetBucketVersioning"], Resource = aws_s3_bucket.state.arn },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.state.arn,
    Condition = { StringLike = { "s3:prefix" = ["state/*", "config/*", "plans/*", "env:/"] } } },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = concat(local.state_objects, local.config_objects, [local.plan_objects]) },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = local.lock_objects },
    { Effect = "Allow", Action = ["s3:GetBucket*", "s3:GetEncryptionConfiguration", "s3:GetLifecycleConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket"], Resource = local.policy_arn },
    { Effect = "Allow", Action = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags"], Resource = local.managed_roles },
    { Effect = "Allow", Action = ["lambda:GetFunction", "lambda:GetFunctionConfiguration", "lambda:GetFunctionConcurrency", "lambda:GetFunctionCodeSigningConfig", "lambda:ListTags", "lambda:GetPolicy", "lambda:ListVersionsByFunction"], Resource = local.lambda_arns },
    { Effect = "Allow", Action = ["ecr:DescribeRepositories", "ecr:DescribeImages", "ecr:GetRepositoryPolicy", "ecr:GetLifecyclePolicy", "ecr:ListTagsForResource", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = local.ecr_arn },
    { Effect = "Allow", Action = ["dynamodb:DescribeTable", "dynamodb:DescribeTimeToLive", "dynamodb:DescribeContinuousBackups", "dynamodb:ListTagsOfResource"], Resource = "arn:aws:dynamodb:${local.region}:${var.account_id}:table/${local.poc}-delivery" },
    { Effect = "Allow", Action = ["states:DescribeStateMachine", "states:ListStateMachineVersions", "states:ListTagsForResource"], Resource = "arn:aws:states:${local.region}:${var.account_id}:stateMachine:${local.poc}-eod" },
    { Effect = "Allow", Action = ["scheduler:GetSchedule", "scheduler:GetScheduleGroup", "scheduler:ListTagsForResource"], Resource = ["arn:aws:scheduler:${local.region}:${var.account_id}:schedule/${local.poc}/${local.poc}-eod", "arn:aws:scheduler:${local.region}:${var.account_id}:schedule-group/${local.poc}"] },
    { Effect = "Allow", Action = ["logs:ListTagsForResource", "logs:ListTagsLogGroup"], Resource = [for function in ["scanner", "reporter"] : "arn:aws:logs:${local.region}:${var.account_id}:log-group:/aws/lambda/${local.poc}-${function}"] },
    { Effect = "Allow", Action = ["cloudwatch:ListTagsForResource"], Resource = "arn:aws:cloudwatch:${local.region}:${var.account_id}:alarm:${local.poc}-workflow-failure" },
    { Effect = "Allow", Action = ["logs:DescribeLogGroups", "cloudwatch:DescribeAlarms", "ses:GetIdentityVerificationAttributes"],
    Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = local.region } } }
  ]
}

resource "aws_iam_role_policy" "terraform" {
  for_each = toset(["plan", "apply"])
  name     = "reviewed-code-release"
  role     = aws_iam_role.release[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.tf_read, each.key == "plan" ? [
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = [local.plan_objects] }
      ] : [
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = local.state_objects },
      { Effect = "Allow", Action = ["lambda:UpdateFunctionCode"], Resource = local.lambda_arns }
    ])
  })
}
