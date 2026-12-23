mock_provider "aws" {}

run "inactive_engine_plan" {
  command = plan
  variables {
    account_id            = "123456789012"
    poc_id                = "offline-poc"
    bucket_name           = "offline-poc-123456789012-ap-south-1"
    reporter_function_arn = "arn:aws:lambda:ap-south-1:123456789012:function:offline-poc-reporter"
    image_uri             = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/offline-poc/scanner@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  }
  assert {
    condition     = aws_scheduler_schedule.eod.state == "DISABLED" && aws_scheduler_schedule.eod.schedule_expression_timezone == "Asia/Kolkata"
    error_message = "Schedule must initially stay disabled and use IST."
  }
  assert {
    condition     = length(aws_iam_role_policy.owner_write) == 0
    error_message = "Owner-tag write policy must initially be absent."
  }
  assert {
    condition     = aws_lambda_function.scanner.package_type == "Image" && aws_lambda_function.scanner.reserved_concurrent_executions == -1
    error_message = "Scanner must run a container image using unreserved account concurrency."
  }
  assert {
    condition     = nonsensitive(aws_lambda_function.scanner.environment[0].variables["SCAN_LOCK_TABLE"]) == "offline-poc-delivery"
    error_message = "Scanner must use the existing POC DynamoDB table for its lease."
  }
}

run "scoped_absent_owner_write_plan" {
  command = plan
  variables {
    account_id                 = "123456789012"
    poc_id                     = "offline-poc"
    bucket_name                = "offline-poc-123456789012-ap-south-1"
    reporter_function_arn      = "arn:aws:lambda:ap-south-1:123456789012:function:offline-poc-reporter"
    image_uri                  = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/offline-poc/scanner@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    enable_owner_tag_write     = true
    enable_schedule            = false
    owner_write_resource_ids   = ["vol-00000000000000001", "eipalloc-00000000000000002"]
    owner_write_require_absent = true
    owner_allowlist            = ["owner@example.invalid"]
    identity_map               = { "arn:aws:iam::123456789012:user/fixture-creator" = "owner@example.invalid" }
  }
  assert {
    condition = toset(jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement[0].Resource) == toset([
      "arn:aws:ec2:ap-south-1:123456789012:volume/vol-00000000000000001",
      "arn:aws:ec2:ap-south-1:123456789012:elastic-ip/eipalloc-00000000000000002"
    ])
    error_message = "Owner writes must be limited to exact approved resource ARNs."
  }
  assert {
    condition     = toset(jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement[0].Action) == toset(["ec2:CreateTags"])
    error_message = "The added policy must grant only CreateTags."
  }
  assert {
    condition = jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement[0].Condition == {
      StringEquals = {
        "aws:RequestedRegion"    = "ap-south-1"
        "ec2:ResourceTag/poc_id" = "offline-poc"
        "aws:RequestTag/owner"   = ["owner@example.invalid"]
      }
      "ForAllValues:StringEquals" = { "aws:TagKeys" = ["owner"] }
      Null                        = { "aws:RequestTag/owner" = "false", "ec2:ResourceTag/owner" = "true" }
    }
    error_message = "The owner-write policy must restrict region, POC identifier, owner key, value and current absence."
  }
  assert {
    condition     = aws_scheduler_schedule.eod.state == "DISABLED" && aws_lambda_function.scanner.environment[0].variables["ENABLE_OWNER_TAG_WRITE"] == "true"
    error_message = "Scoped owner writing must not activate the schedule."
  }
}

run "owner_write_without_resource_scope_fails" {
  command = plan
  variables {
    account_id               = "123456789012"
    poc_id                   = "offline-poc"
    bucket_name              = "offline-poc-123456789012-ap-south-1"
    reporter_function_arn    = "arn:aws:lambda:ap-south-1:123456789012:function:offline-poc-reporter"
    image_uri                = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/offline-poc/scanner@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    enable_owner_tag_write   = true
    owner_write_resource_ids = []
    owner_allowlist          = ["owner@example.invalid"]
    identity_map             = { "arn:aws:iam::123456789012:user/fixture-creator" = "owner@example.invalid" }
  }
  expect_failures = [terraform_data.boundary]
}

run "account_owner_write_and_daily_schedule" {
  command = plan
  variables {
    account_id                 = "123456789012"
    poc_id                     = "offline-poc"
    bucket_name                = "offline-poc-123456789012-ap-south-1"
    reporter_function_arn      = "arn:aws:lambda:ap-south-1:123456789012:function:offline-poc-reporter"
    image_uri                  = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/offline-poc/scanner@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    enable_owner_tag_write     = true
    enable_schedule            = true
    owner_write_scope          = "account"
    owner_write_resource_ids   = []
    owner_write_require_absent = false
    owner_allowlist            = ["owner@example.invalid"]
    identity_map               = { "arn:aws:iam::123456789012:user/creator" = "owner@example.invalid" }
  }
  assert {
    condition = alltrue([for statement in jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement : toset(statement.Resource) == toset([
      "arn:aws:ec2:ap-south-1:123456789012:instance/*", "arn:aws:ec2:ap-south-1:123456789012:volume/*", "arn:aws:ec2:ap-south-1:123456789012:elastic-ip/*"
    ]) && toset(statement.Action) == toset(["ec2:CreateTags"]) && statement.Condition.StringEquals["aws:RequestedRegion"] == "ap-south-1" && toset(statement.Condition.StringEquals["aws:RequestTag/owner"]) == toset(["owner@example.invalid"])])
    error_message = "Account scope must be limited to three Mumbai resource types and the approved owner tag value."
  }
  assert {
    condition     = length(jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement) == 2 && jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement[0].Condition.Null["ec2:ResourceTag/owner"] == "true" && jsondecode(aws_iam_role_policy.owner_write[0].policy).Statement[1].Condition.StringEquals["ec2:ResourceTag/owner"] == ""
    error_message = "Account scope must require absent or empty owner tags at authorization."
  }
  assert {
    condition     = aws_scheduler_schedule.eod.state == "ENABLED" && aws_scheduler_schedule.eod.schedule_expression == "cron(30 17 * * ? *)" && aws_scheduler_schedule.eod.schedule_expression_timezone == "Asia/Kolkata" && aws_lambda_function.scanner.environment[0].variables["OWNER_WRITE_SCOPE"] == "account"
    error_message = "Account owner writes and the approved daily IST schedule must be represented."
  }
}
