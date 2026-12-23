locals {
  lambda_retry = [{
    ErrorEquals     = ["Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException", "Lambda.TooManyRequestsException"]
    IntervalSeconds = 2
    BackoffRate     = 2
    MaxAttempts     = 2
  }]
}
resource "aws_iam_role" "workflow" {
  name = "${local.workflow_name}-workflow"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "states.amazonaws.com" }, Action = "sts:AssumeRole",
    Condition = { StringEquals = { "aws:SourceAccount" = var.account_id },
    ArnLike = { "aws:SourceArn" = "arn:aws:states:${var.region}:${var.account_id}:stateMachine:${local.workflow_name}" } }
  }] })
}
resource "aws_iam_role_policy" "workflow" {
  role = aws_iam_role.workflow.id
  name = "invoke-poc-functions"
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = "lambda:InvokeFunction",
    Resource = [aws_lambda_function.scanner.arn, var.reporter_function_arn]
  }] })
}
resource "aws_sfn_state_machine" "eod" {
  name     = local.workflow_name
  role_arn = aws_iam_role.workflow.arn
  type     = "STANDARD"
  definition = jsonencode({
    StartAt        = "Scan"
    TimeoutSeconds = 300
    States = {
      Scan = {
        Type       = "Task", Resource = "arn:aws:states:::lambda:invoke", TimeoutSeconds = 220,
        Parameters = { FunctionName = aws_lambda_function.scanner.arn, "Payload.$" = "$" },
        OutputPath = "$.Payload", Retry = local.lambda_retry,
        Catch      = [{ ErrorEquals = ["States.ALL"], ResultPath = null, Next = "Report" }],
        Next       = "ScanOutcome"
      }
      ScanOutcome = {
        Type    = "Choice"
        Choices = [{ Variable = "$.scan_lock_status", StringEquals = "BUSY", Next = "OverlapSkipped" }]
        Default = "Report"
      }
      Report = {
        Type       = "Task", Resource = "arn:aws:states:::lambda:invoke", TimeoutSeconds = 50,
        Parameters = { FunctionName = var.reporter_function_arn, "Payload.$" = "$" },
        OutputPath = "$.Payload", Retry = local.lambda_retry, Next = "ScanComplete"
      }
      ScanComplete = {
        Type    = "Choice",
        Choices = [{ Variable = "$.scan_status", StringEquals = "COMPLETE", Next = "Success" }],
        Default = "Incomplete"
      }
      Success        = { Type = "Succeed" }
      OverlapSkipped = { Type = "Succeed", Comment = "Another scanner owns the lease; no scan or report is started for this overlap." }
      Incomplete     = { Type = "Fail", Error = "IncompleteScan", Cause = "Review private scan evidence and delivery status" }
    }
  })
  depends_on = [aws_iam_role_policy.workflow]
}
resource "aws_scheduler_schedule_group" "poc" {
  name = var.poc_id
}
resource "aws_iam_role" "scheduler" {
  name = "${var.poc_id}-scheduler"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Principal = { Service = "scheduler.amazonaws.com" }, Action = "sts:AssumeRole",
    Condition = { StringEquals = { "aws:SourceAccount" = var.account_id, "aws:SourceArn" = aws_scheduler_schedule_group.poc.arn } }
  }] })
}
resource "aws_iam_role_policy" "scheduler" {
  role = aws_iam_role.scheduler.id
  name = "start-poc-workflow"
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Action = "states:StartExecution", Resource = aws_sfn_state_machine.eod.arn
  }] })
}
resource "aws_scheduler_schedule" "eod" {
  name                         = "${var.poc_id}-eod"
  group_name                   = aws_scheduler_schedule_group.poc.name
  schedule_expression          = "cron(30 17 * * ? *)"
  schedule_expression_timezone = "Asia/Kolkata"
  state                        = var.enable_schedule ? "ENABLED" : "DISABLED"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_sfn_state_machine.eod.arn
    role_arn = aws_iam_role.scheduler.arn
    # Keep the Scheduler context token literal; jsonencode escapes angle brackets.
    input = "{\"mode\":\"scheduled\",\"scheduled_time\":\"<aws.scheduler.scheduled-time>\"}"
    retry_policy {
      maximum_event_age_in_seconds = 300
      maximum_retry_attempts       = 2
    }
  }
  depends_on = [aws_iam_role_policy.scheduler]
}
resource "aws_cloudwatch_metric_alarm" "workflow_failure" {
  alarm_name          = "${var.poc_id}-workflow-failure"
  alarm_description   = "POC workflow execution failed or timed out; review private evidence."
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  threshold           = 1
  treat_missing_data  = "notBreaching"
  metric_query {
    id          = "failures"
    expression  = "SUM([failed,timedout])"
    label       = "Workflow failures"
    return_data = true
  }
  metric_query {
    id = "failed"
    metric {
      namespace   = "AWS/States"
      metric_name = "ExecutionsFailed"
      period      = 300
      stat        = "Sum"
      dimensions  = { StateMachineArn = aws_sfn_state_machine.eod.arn }
    }
  }
  metric_query {
    id = "timedout"
    metric {
      namespace   = "AWS/States"
      metric_name = "ExecutionsTimedOut"
      period      = 300
      stat        = "Sum"
      dimensions  = { StateMachineArn = aws_sfn_state_machine.eod.arn }
    }
  }
}
