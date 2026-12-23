locals {
  poc    = "custodian-poc"
  region = "ap-south-1"
  # New GitHub repositories use the immutable OIDC subject (owner/repository IDs).
  repository  = "pradnyakapadne@88652856/AWS_Automation_POC@1508427469"
  oidc_host   = "token.actions.githubusercontent.com"
  bucket_name = "${local.poc}-${var.account_id}-${local.region}-cicd-state"
  policy_arn  = "arn:aws:s3:::${local.poc}-${var.account_id}-${local.region}"
  ecr_arn     = "arn:aws:ecr:${local.region}:${var.account_id}:repository/${local.poc}/scanner"
  lambda_arns = [for name in ["scanner", "reporter"] : "arn:aws:lambda:${local.region}:${var.account_id}:function:${local.poc}-${name}"]
  environments = {
    image  = { name = "poc-image-publish", role = "ci-image-publisher" }
    policy = { name = "poc-policy-publish", role = "ci-policy-publisher" }
    plan   = { name = "poc-terraform-plan", role = "ci-tf-plan" }
    apply  = { name = "poc-terraform-apply", role = "ci-tf-apply" }
  }
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1
  url   = "https://${local.oidc_host}"
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_oidc_provider ? 1 : 0
  url            = "https://${local.oidc_host}"
  client_id_list = ["sts.amazonaws.com"]
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket" "state" {
  bucket        = local.bucket_name
  force_destroy = false
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_lifecycle_configuration" "plans" {
  bucket     = aws_s3_bucket.state.id
  depends_on = [aws_s3_bucket_versioning.state]
  rule {
    id     = "expire-reviewed-plans"
    status = "Enabled"
    filter { prefix = "plans/" }
    expiration { days = 7 }
    noncurrent_version_expiration { noncurrent_days = 7 }
  }
}

resource "aws_s3_bucket_policy" "tls" {
  bucket = aws_s3_bucket.state.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Deny", Principal = "*", Action = "s3:*",
    Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"],
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
  depends_on = [aws_s3_bucket_public_access_block.state]
}

resource "aws_iam_role" "release" {
  for_each             = local.environments
  name                 = "${local.poc}-${each.value.role}"
  max_session_duration = 3600
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Action = "sts:AssumeRoleWithWebIdentity",
    Principal = { Federated = var.create_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn },
    Condition = { StringEquals = {
      "${local.oidc_host}:aud" = "sts.amazonaws.com"
      "${local.oidc_host}:sub" = "repo:${local.repository}:environment:${each.value.name}"
    } }
  }] })
}

resource "aws_iam_role_policy" "image" {
  name = "publish-scanner-image"
  role = aws_iam_role.release["image"].name
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
    { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:DescribeImages", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = local.ecr_arn }
  ] })
}

resource "aws_iam_role_policy" "policy" {
  name = "publish-policy-release"
  role = aws_iam_role.release["policy"].name
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = ["s3:GetObject", "s3:GetObjectVersion", "s3:PutObject"],
    Resource = ["${local.policy_arn}/${local.poc}/policies/active.json", "${local.policy_arn}/${local.poc}/policies/releases/*"]
  }] })
}
