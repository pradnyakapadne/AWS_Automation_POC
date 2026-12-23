locals {
  state_object   = "${aws_s3_bucket.state.arn}/state/runtime.tfstate"
  lock_object    = "${local.state_object}.tflock"
  config_object  = "${aws_s3_bucket.state.arn}/config/runtime.tfvars.json"
  plan_objects   = "${aws_s3_bucket.state.arn}/plans/runtime/*"
  scanner_role   = "arn:aws:iam::${var.account_id}:role/${local.poc}-scanner"
  scheduler_role = "arn:aws:iam::${var.account_id}:role/${local.poc}-scheduler"
  runtime_roles  = [local.scanner_role, local.scheduler_role]
  schedule_arns  = ["arn:aws:scheduler:${local.region}:${var.account_id}:schedule/${local.poc}/${local.poc}-eod", "arn:aws:scheduler:${local.region}:${var.account_id}:schedule-group/${local.poc}"]
  log_arn        = "arn:aws:logs:${local.region}:${var.account_id}:log-group:/aws/lambda/${local.poc}-scanner"
  tf_read = [
    { Effect = "Allow", Action = ["s3:GetBucketLocation", "s3:GetBucketVersioning"], Resource = aws_s3_bucket.state.arn },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.state.arn,
    Condition = { StringLike = { "s3:prefix" = ["state/runtime.tfstate*", "env:/"] } } },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = [local.state_object, local.config_object, local.plan_objects] },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], Resource = local.lock_object },
    { Effect = "Allow", Action = ["iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags"], Resource = local.runtime_roles },
    { Effect = "Allow", Action = ["lambda:GetFunction", "lambda:GetFunctionConfiguration", "lambda:GetFunctionConcurrency", "lambda:GetFunctionCodeSigningConfig", "lambda:GetFunctionEventInvokeConfig", "lambda:ListFunctionEventInvokeConfigs", "lambda:ListTags", "lambda:GetPolicy", "lambda:ListVersionsByFunction"], Resource = local.lambda_arn },
    { Effect = "Allow", Action = ["ecr:DescribeRepositories", "ecr:DescribeImages", "ecr:GetRepositoryPolicy", "ecr:GetLifecyclePolicy", "ecr:ListTagsForResource", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = local.ecr_arn },
    { Effect = "Allow", Action = ["scheduler:GetSchedule", "scheduler:GetScheduleGroup", "scheduler:ListTagsForResource"], Resource = local.schedule_arns },
    { Effect = "Allow", Action = ["logs:ListTagsForResource", "logs:ListTagsLogGroup"], Resource = [local.log_arn, "${local.log_arn}:*"] },
    { Effect = "Allow", Action = "logs:DescribeLogGroups", Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = local.region } } }
  ]
  tf_apply = [
    { Effect = "Allow", Action = "s3:PutObject", Resource = local.state_object },
    { Effect = "Allow", Action = ["iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:UpdateAssumeRolePolicy", "iam:TagRole", "iam:UntagRole"], Resource = local.runtime_roles },
    { Effect = "Allow", Action = "iam:PassRole", Resource = local.scanner_role, Condition = { StringEquals = { "iam:PassedToService" = "lambda.amazonaws.com" } } },
    { Effect = "Allow", Action = "iam:PassRole", Resource = local.scheduler_role, Condition = { StringEquals = { "iam:PassedToService" = "scheduler.amazonaws.com" } } },
    { Effect = "Allow", Action = ["lambda:UpdateFunctionConfiguration", "lambda:PutFunctionEventInvokeConfig", "lambda:TagResource", "lambda:UntagResource"], Resource = local.lambda_arn },
    { Effect = "Allow", Action = ["ecr:PutLifecyclePolicy", "ecr:SetRepositoryPolicy", "ecr:PutImageTagMutability", "ecr:PutImageScanningConfiguration", "ecr:TagResource", "ecr:UntagResource"], Resource = local.ecr_arn },
    { Effect = "Allow", Action = ["scheduler:UpdateSchedule", "scheduler:TagResource", "scheduler:UntagResource"], Resource = local.schedule_arns },
    { Effect = "Allow", Action = ["logs:PutRetentionPolicy", "logs:TagResource", "logs:UntagResource"], Resource = [local.log_arn, "${local.log_arn}:*"] }
  ]
}

resource "aws_iam_role_policy" "terraform" {
  for_each = toset(["plan", "apply"])
  name     = "reviewed-code-release"
  role     = aws_iam_role.release[each.key].name
  policy = each.key == "plan" ? jsonencode({ Version = "2012-10-17", Statement = concat(local.tf_read, [
    { Effect = "Allow", Action = "s3:PutObject", Resource = local.plan_objects }
  ]) }) : jsonencode({ Version = "2012-10-17", Statement = concat(local.tf_read, local.tf_apply) })
}
