locals {
  poc     = "custodian-poc"
  region  = "ap-south-1"
  account = var.account_id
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
      ACCOUNT_ID             = local.account
      ENABLE_OWNER_TAG_WRITE = tostring(var.enable_owner_tag_write)
      IDENTITY_MAP           = jsonencode(var.identity_map)
      SENDER                 = var.sender_email
      RECIPIENTS             = jsonencode(var.recipient_emails)
      AWS_MAX_ATTEMPTS       = "2"
      AWS_RETRY_MODE         = "standard"
    }
  }
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [image_uri]
    precondition {
      condition     = startswith(var.image_uri, "${local.account}.dkr.ecr.${local.region}.amazonaws.com/")
      error_message = "Use the approved account's ECR repository."
    }
    precondition {
      condition     = alltrue([for principal in keys(var.identity_map) : startswith(principal, "arn:aws:iam::${local.account}:user/")]) && (!var.enable_owner_tag_write || length(var.identity_map) > 0)
      error_message = "Owner writes require an approved mapping of IAM users in this account."
    }
  }
  depends_on = [aws_cloudwatch_log_group.scanner, aws_iam_role_policy.scanner, aws_iam_role_policy.owner_write]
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
  schedule_expression          = "cron(30 17 * * ? *)"
  schedule_expression_timezone = "Asia/Kolkata"
  state                        = var.enable_schedule ? "ENABLED" : "DISABLED"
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
