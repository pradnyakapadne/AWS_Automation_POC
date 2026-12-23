locals {
  prefix        = var.poc_id
  bucket_name   = "${var.poc_id}-${var.account_id}-${var.region}"
  policy_path   = "${var.poc_id}/policies/"
  evidence_path = "${var.poc_id}/custodian/"
  history_path  = "${var.poc_id}/history/"
  reporter_name = "${var.poc_id}-reporter"
  reporter_zip  = abspath("${path.module}/../../build/reporter.zip")
  lambda_trust = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { Service = "lambda.amazonaws.com" }, Action = "sts:AssumeRole"
  }] })
  operator_trust = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect = "Allow", Principal = { AWS = var.operator_principal_arn }, Action = "sts:AssumeRole"
  }] })
}

resource "terraform_data" "account_boundary" {
  lifecycle {
    precondition {
      condition     = startswith(var.operator_principal_arn, "arn:aws:iam::${var.account_id}:")
      error_message = "The operator must belong to the standalone account."
    }
    precondition {
      condition     = alltrue([for email in var.verify_new_identities : contains(concat([var.sender_email], var.recipient_emails), email)])
      error_message = "Verification is limited to the approved sender and recipients."
    }
    precondition {
      condition     = !var.enable_email_delivery || (var.sender_email != "" && length(var.recipient_emails) > 0)
      error_message = "Email delivery requires the approved sender and at least one recipient."
    }
  }
}

resource "aws_s3_bucket" "poc" {
  bucket        = local.bucket_name
  force_destroy = false
}
resource "aws_s3_bucket_public_access_block" "poc" {
  bucket                  = aws_s3_bucket.poc.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}
resource "aws_s3_bucket_ownership_controls" "poc" {
  bucket = aws_s3_bucket.poc.id
  rule { object_ownership = "BucketOwnerEnforced" }
}
resource "aws_s3_bucket_server_side_encryption_configuration" "poc" {
  bucket = aws_s3_bucket.poc.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}
resource "aws_s3_bucket_versioning" "poc" {
  bucket = aws_s3_bucket.poc.id
  versioning_configuration { status = "Enabled" }
}
resource "aws_s3_bucket_lifecycle_configuration" "poc" {
  bucket     = aws_s3_bucket.poc.id
  depends_on = [aws_s3_bucket_versioning.poc]
  rule {
    id     = "expire-scan-evidence"
    status = "Enabled"
    filter { prefix = local.evidence_path }
    expiration { days = 30 }
    noncurrent_version_expiration { noncurrent_days = 1 }
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
  rule {
    id     = "remove-expired-evidence-markers"
    status = "Enabled"
    filter { prefix = local.evidence_path }
    expiration { expired_object_delete_marker = true }
  }
  rule {
    id     = "expire-old-history-cache-versions"
    status = "Enabled"
    filter { prefix = local.history_path }
    noncurrent_version_expiration { noncurrent_days = 30 }
  }
}
resource "aws_s3_bucket_policy" "tls_only" {
  bucket = aws_s3_bucket.poc.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Sid       = "DenyInsecureTransport", Effect = "Deny", Principal = "*", Action = "s3:*",
    Resource  = [aws_s3_bucket.poc.arn, "${aws_s3_bucket.poc.arn}/*"],
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
  depends_on = [aws_s3_bucket_public_access_block.poc]
}

resource "aws_ecr_repository" "scanner" {
  name                 = "${local.prefix}/scanner"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false
  encryption_configuration { encryption_type = "AES256" }
  image_scanning_configuration { scan_on_push = false }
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
    Condition = { ArnLike = { "aws:SourceArn" = "arn:aws:lambda:${var.region}:${var.account_id}:function:${var.poc_id}-scanner" } }
  }] })
}

resource "aws_dynamodb_table" "delivery" {
  name         = "${local.prefix}-delivery"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "run_id"
  attribute {
    name = "run_id"
    type = "S"
  }
  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

resource "aws_ses_email_identity" "new" {
  count      = nonsensitive(length(var.verify_new_identities))
  email      = var.verify_new_identities[count.index]
  depends_on = [terraform_data.account_boundary]
}

resource "aws_cloudwatch_log_group" "reporter" {
  name              = "/aws/lambda/${local.reporter_name}"
  retention_in_days = 14
}
resource "aws_iam_role" "reporter" {
  name               = local.reporter_name
  assume_role_policy = local.lambda_trust
}
resource "aws_iam_role_policy" "reporter" {
  role = aws_iam_role.reporter.id
  name = "report-delivery"
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${aws_cloudwatch_log_group.reporter.arn}:*" },
    { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.poc.arn}/${local.evidence_path}*" },
    { Effect = "Allow", Action = ["s3:PutObject"], Resource = ["${aws_s3_bucket.poc.arn}/${local.evidence_path}*/report.json", "${aws_s3_bucket.poc.arn}/${local.evidence_path}*/report.html", "${aws_s3_bucket.poc.arn}/${local.evidence_path}*/delivery-payload.json"] }
  ] })
}

resource "aws_iam_role_policy" "reporter_email" {
  count = var.enable_email_delivery ? 1 : 0
  role  = aws_iam_role.reporter.id
  name  = "approved-email-delivery"
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.delivery.arn },
    { Effect = "Allow", Action = ["ses:SendEmail"], Resource = "arn:aws:ses:${var.region}:${var.account_id}:identity/${var.sender_email}",
    Condition = { StringEquals = { "ses:FromAddress" = var.sender_email }, "ForAllValues:StringEquals" = { "ses:Recipients" = var.recipient_emails } } }
  ] })
}
resource "aws_lambda_function" "reporter" {
  function_name    = local.reporter_name
  role             = aws_iam_role.reporter.arn
  filename         = local.reporter_zip
  source_code_hash = filebase64sha256(local.reporter_zip)
  handler          = "src.reporter.handler.handler"
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  timeout          = 45
  memory_size      = 512
  environment {
    variables = {
      ACCOUNT_ID             = var.account_id
      ACCOUNT_ALIAS          = var.account_alias
      POC_ID                 = var.poc_id
      POC_REGION             = var.region
      BUCKET_NAME            = aws_s3_bucket.poc.id
      SEND_TABLE             = aws_dynamodb_table.delivery.name
      EMAIL_DELIVERY_ENABLED = tostring(var.enable_email_delivery)
      SENDER                 = var.sender_email
      RECIPIENTS             = jsonencode(var.recipient_emails)
    }
  }
  depends_on = [aws_iam_role_policy.reporter, aws_iam_role_policy.reporter_email, aws_cloudwatch_log_group.reporter, terraform_data.account_boundary]
}

resource "aws_iam_role" "publisher" {
  name               = "${local.prefix}-policy-publisher"
  assume_role_policy = local.operator_trust
  depends_on         = [terraform_data.account_boundary]
}
resource "aws_iam_role_policy" "publisher" {
  name = "publish-policy-release"
  role = aws_iam_role.publisher.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"],
    Resource = ["${aws_s3_bucket.poc.arn}/${local.policy_path}active.json", "${aws_s3_bucket.poc.arn}/${local.policy_path}releases/*"]
  }] })
}
