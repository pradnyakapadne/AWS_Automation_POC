mock_provider "aws" {}

variables {
  account_id           = "123456789012"
  create_oidc_provider = true
}

run "scoped_release_bootstrap" {
  command = apply
  assert {
    condition     = aws_s3_bucket.state.bucket == "custodian-poc-123456789012-ap-south-1-cicd-state" && !aws_s3_bucket.state.force_destroy
    error_message = "State storage must be dedicated and protected against force destroy."
  }
  assert {
    condition     = aws_s3_bucket_public_access_block.state.block_public_acls && aws_s3_bucket_public_access_block.state.block_public_policy && aws_s3_bucket_public_access_block.state.ignore_public_acls && aws_s3_bucket_public_access_block.state.restrict_public_buckets
    error_message = "Block all public state access."
  }
  assert {
    condition     = one(aws_s3_bucket_versioning.state.versioning_configuration).status == "Enabled"
    error_message = "State bucket versioning is required."
  }
  assert {
    condition     = alltrue([for key, role in aws_iam_role.release : jsondecode(role.assume_role_policy).Statement[0].Condition.StringEquals["token.actions.githubusercontent.com:sub"] == "repo:pradnyakapadne@88652856/AWS_Automation_POC@1508427469:environment:${local.environments[key].name}"])
    error_message = "OIDC subjects must name exactly the approved repository and environment."
  }
  assert {
    condition     = !strcontains(aws_iam_role_policy.terraform["plan"].policy, "lambda:UpdateFunctionCode") && strcontains(aws_iam_role_policy.terraform["apply"].policy, "lambda:UpdateFunctionCode")
    error_message = "Only the apply role can update Lambda code."
  }
  assert {
    condition     = alltrue([for role in aws_iam_role_policy.terraform : !strcontains(role.policy, "ec2:") && !strcontains(role.policy, "lambda:UpdateFunctionConfiguration") && !strcontains(role.policy, "scheduler:UpdateSchedule") && !strcontains(role.policy, "iam:PutRolePolicy")])
    error_message = "Routine code deployment cannot alter runtime permissions, workload or scheduling."
  }
}
