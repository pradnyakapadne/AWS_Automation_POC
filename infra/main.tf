locals {
  poc      = "custodian-poc"
  config   = yamldecode(file("${path.module}/../config.yaml"))
  region   = local.config.aws.home_region
  revision = sha256(join("", [for filename in ["config.yaml", "policies.yml"] : file("${path.module}/../${filename}")]))
  account  = local.config.aws.account_id
}

resource "aws_ecr_repository" "scanner" {
  name                 = "${local.poc}/scanner"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  encryption_configuration { encryption_type = "AES256" }
  image_scanning_configuration { scan_on_push = false }
  lifecycle { prevent_destroy = true }
}
resource "aws_ecr_lifecycle_policy" "scanner" {
  repository = aws_ecr_repository.scanner.name
  policy = jsonencode({ rules = [{
    rulePriority = 1, description = "Expire untagged images after 14 days",
    selection    = { tagStatus = "untagged", countType = "sinceImagePushed", countUnit = "days", countNumber = 14 },
    action       = { type = "expire" }
  }] })
}
resource "aws_ecr_repository_policy" "scanner" {
  repository = aws_ecr_repository.scanner.name
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Sid       = "LambdaECRImageRetrievalPolicy", Effect = "Allow",
    Principal = { Service = "lambda.amazonaws.com" },
    Action    = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
    Condition = { ArnLike = { "aws:SourceArn" = "arn:aws:lambda:${local.region}:${local.account}:function:${local.poc}-scanner" } }
  }] })
}

resource "aws_cloudwatch_log_group" "scanner" {
  name              = "/aws/lambda/${local.poc}-scanner"
  retention_in_days = 14
}
resource "aws_iam_role" "scanner" {
  name = "${local.poc}-scanner"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}
resource "aws_lambda_function" "scanner" {
  function_name                  = "${local.poc}-scanner"
  role                           = aws_iam_role.scanner.arn
  package_type                   = "Image"
  image_uri                      = var.image_uri
  architectures                  = ["x86_64"]
  timeout                        = 900
  memory_size                    = 1024
  reserved_concurrent_executions = -1

  environment {
    variables = {
      ACCOUNT_ID       = local.account
      SCAN_REVISION    = local.revision
      AWS_MAX_ATTEMPTS = "2"
      AWS_RETRY_MODE   = "standard"
    }
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [image_uri]
    precondition {
      condition     = startswith(var.image_uri, "${aws_ecr_repository.scanner.repository_url}@sha256:")
      error_message = "Use the approved account's ECR repository."
    }
    precondition {
      condition     = local.account == var.account_id && !local.config.ownership.auto_tag && length(local.config.aws.regions) > 0
      error_message = "Check the approved account, regional scope and mandatory report-only setting."
    }
  }
  depends_on = [aws_cloudwatch_log_group.scanner, aws_iam_role_policy.scanner]
}
resource "aws_lambda_function_event_invoke_config" "scanner" {
  function_name                = aws_lambda_function.scanner.function_name
  maximum_event_age_in_seconds = 900
  maximum_retry_attempts       = 1
}

resource "aws_scheduler_schedule_group" "poc" {
  name = local.poc
}
resource "aws_iam_role" "scheduler" {
  name = "${local.poc}-scheduler"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Principal = { Service = "scheduler.amazonaws.com" }, Action = "sts:AssumeRole",
    Condition = { StringEquals = { "aws:SourceAccount" = local.account, "aws:SourceArn" = aws_scheduler_schedule_group.poc.arn } }
  }] })
}
resource "aws_iam_role_policy" "scheduler" {
  # Retain the deployed policy name/address during migration.
  name = "start-poc-workflow"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.scanner.arn
  }] })
}
resource "aws_scheduler_schedule" "eod" {
  name                         = "${local.poc}-eod"
  group_name                   = aws_scheduler_schedule_group.poc.name
  schedule_expression          = local.config.schedule.expression
  schedule_expression_timezone = local.config.schedule.timezone
  state                        = local.config.schedule.enabled ? "ENABLED" : "DISABLED"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_lambda_function.scanner.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = "{\"mode\":\"scheduled\",\"scheduled_time\":\"<aws.scheduler.scheduled-time>\"}"
    retry_policy {
      maximum_event_age_in_seconds = 300
      maximum_retry_attempts       = 1
    }
  }
  depends_on = [aws_iam_role_policy.scheduler]
}
