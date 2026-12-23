mock_provider "aws" {}

run "common_plan" {
  command = plan
  variables {
    account_id             = "123456789012"
    poc_id                 = "offline-poc"
    operator_principal_arn = "arn:aws:iam::123456789012:role/synthetic"
    sender_email           = ""
    recipient_emails       = []
    enable_email_delivery  = false
    verify_new_identities  = []
  }
  assert {
    condition     = aws_s3_bucket.poc.force_destroy == false && aws_s3_bucket_versioning.poc.versioning_configuration[0].status == "Enabled"
    error_message = "Evidence bucket must be versioned and protected against forced deletion."
  }
  assert {
    condition     = length(aws_ses_email_identity.new) == 0
    error_message = "Default common plan must not create verification identities."
  }
  assert {
    condition     = length(aws_iam_role_policy.reporter_email) == 0 && nonsensitive(aws_lambda_function.reporter.environment[0].variables["EMAIL_DELIVERY_ENABLED"]) == "false"
    error_message = "Default common plan must disable email and grant no email-delivery policy."
  }
  assert {
    condition     = aws_lambda_function.reporter.memory_size == 512
    error_message = "Unexpected report Lambda size."
  }
}

run "reject_unconfigured_email_enablement" {
  command = plan
  variables {
    account_id             = "123456789012"
    poc_id                 = "offline-poc"
    operator_principal_arn = "arn:aws:iam::123456789012:role/synthetic"
    sender_email           = ""
    recipient_emails       = []
    verify_new_identities  = []
    enable_email_delivery  = true
  }
  expect_failures = [terraform_data.account_boundary]
}
