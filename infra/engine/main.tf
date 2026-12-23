locals {
  scanner_name         = "${var.poc_id}-scanner"
  workflow_name        = "${var.poc_id}-eod"
  bucket_arn           = "arn:aws:s3:::${var.bucket_name}"
  evidence             = "${local.bucket_arn}/${var.poc_id}/custodian/*"
  policies             = "${local.bucket_arn}/${var.poc_id}/policies/*"
  history              = "${local.bucket_arn}/${var.poc_id}/history/creation.json"
  scan_lock_table      = "${var.poc_id}-delivery"
  scan_lock_table_arn  = "arn:aws:dynamodb:${var.region}:${var.account_id}:table/${local.scan_lock_table}"
  tag_resource_types   = { i = "instance", vol = "volume", eipalloc = "elastic-ip" }
  tag_resources        = var.owner_write_scope == "account" ? [for kind in sort(values(local.tag_resource_types)) : "arn:aws:ec2:${var.region}:${var.account_id}:${kind}/*"] : [for resource_id in sort(tolist(var.owner_write_resource_ids)) : "arn:aws:ec2:${var.region}:${var.account_id}:${local.tag_resource_types[split("-", resource_id)[0]]}/${resource_id}"]
  normalized_allowlist = distinct([for email in var.owner_allowlist : lower(trimspace(email))])
  owner_write_conditions = merge({ "aws:RequestedRegion" = var.region, "aws:RequestTag/owner" = local.normalized_allowlist }, var.owner_write_scope == "explicit" ? {
    "ec2:ResourceTag/poc_id" = var.poc_id
  } : {})
}
resource "terraform_data" "boundary" {
  lifecycle {
    precondition {
      condition     = var.bucket_name == "${var.poc_id}-${var.account_id}-${var.region}" && var.reporter_function_arn == "arn:aws:lambda:${var.region}:${var.account_id}:function:${var.poc_id}-reporter" && startswith(var.image_uri, "${var.account_id}.dkr.ecr.${var.region}.amazonaws.com/${var.poc_id}/scanner@")
      error_message = "Common bucket, reporter and image must match the POC in the approved standalone account."
    }
    precondition {
      condition     = alltrue([for principal in keys(var.identity_map) : can(regex("^arn:aws:(iam|sts)::${var.account_id}:", principal))])
      error_message = "Mapped owner principals must belong to this standalone account."
    }
    precondition {
      condition     = !var.enable_owner_tag_write || (length(var.identity_map) > 0 && length(var.owner_allowlist) > 0 && (var.owner_write_scope == "account" ? length(var.owner_write_resource_ids) == 0 : length(var.owner_write_resource_ids) > 0))
      error_message = "Owner writes require an approved identity mapping, email allowlist, and a consistent explicit-ID or account-wide scope."
    }
    precondition {
      condition     = !var.enable_owner_tag_write || alltrue([for email in values(var.identity_map) : contains(local.normalized_allowlist, lower(trimspace(email)))])
      error_message = "All mapped emails must be in the approved owner allowlist."
    }
  }
}
resource "aws_cloudwatch_log_group" "scanner" {
  name              = "/aws/lambda/${local.scanner_name}"
  retention_in_days = 14
}
resource "aws_iam_role" "scanner" {
  name = local.scanner_name
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
}
resource "aws_iam_role_policy" "scanner" {
  name = "inventory-and-evidence"
  role = aws_iam_role.scanner.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.scanner.arn}:*" },
    { Effect = "Allow", Action = ["ec2:DescribeInstances", "ec2:DescribeVolumes", "ec2:DescribeAddresses", "ec2:DescribeNetworkInterfaces", "ec2:DescribeTags", "cloudtrail:LookupEvents"],
    Resource = "*", Condition = { StringEquals = { "aws:RequestedRegion" = var.region } } },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = local.bucket_arn },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion"], Resource = local.policies },
    { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject"], Resource = [local.evidence, local.history] },
    { Effect = "Allow", Action = ["dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = local.scan_lock_table_arn,
    Condition = { "ForAllValues:StringEquals" = { "dynamodb:LeadingKeys" = ["lock:scanner"] }, Null = { "dynamodb:LeadingKeys" = "false" } } }
  ] })
}
resource "aws_iam_role_policy" "owner_write" {
  count = var.enable_owner_tag_write ? 1 : 0
  name  = "guarded-owner-write"
  role  = aws_iam_role.scanner.id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([{
    Effect = "Allow", Action = ["ec2:CreateTags"], Resource = local.tag_resources,
    Condition = {
      StringEquals                = local.owner_write_conditions,
      "ForAllValues:StringEquals" = { "aws:TagKeys" = ["owner"] },
      Null = merge({ "aws:RequestTag/owner" = "false" }, var.owner_write_require_absent || var.owner_write_scope == "account" ? {
        "ec2:ResourceTag/owner" = "true"
      } : {})
    }
    }], var.owner_write_scope == "account" && !var.owner_write_require_absent ? [{
    Effect = "Allow", Action = ["ec2:CreateTags"], Resource = local.tag_resources,
    Condition = {
      StringEquals                = merge(local.owner_write_conditions, { "ec2:ResourceTag/owner" = "" })
      "ForAllValues:StringEquals" = { "aws:TagKeys" = ["owner"] }
      Null                        = { "aws:RequestTag/owner" = "false", "ec2:ResourceTag/owner" = "false" }
    }
  }] : []) })
}
resource "aws_lambda_function" "scanner" {
  function_name = local.scanner_name
  role          = aws_iam_role.scanner.arn
  package_type  = "Image"
  image_uri     = var.image_uri
  architectures = ["x86_64"]
  timeout       = 210
  memory_size   = 1024

  reserved_concurrent_executions = -1
  environment {
    variables = merge({
      ACCOUNT_ID             = var.account_id
      ACCOUNT_ALIAS          = var.account_alias
      POC_ID                 = var.poc_id
      POC_REGION             = var.region
      BUCKET_NAME            = var.bucket_name
      SCAN_LOCK_TABLE        = local.scan_lock_table
      ENABLE_OWNER_TAG_WRITE = tostring(var.enable_owner_tag_write)
      OWNER_ALLOWLIST        = jsonencode(local.normalized_allowlist)
      IDENTITY_MAP           = jsonencode(var.identity_map)
      AFTER_HOURS_EXCEPTIONS = jsonencode(var.after_hours_exceptions)
      AWS_MAX_ATTEMPTS       = "4"
      AWS_RETRY_MODE         = "standard"
    }, var.owner_write_scope == "account" ? { OWNER_WRITE_SCOPE = "account" } : {})
  }
  depends_on = [aws_cloudwatch_log_group.scanner, aws_iam_role_policy.scanner, aws_iam_role_policy.owner_write, terraform_data.boundary]
}
