output "state_bucket" {
  value = aws_s3_bucket.state.id
}

output "release_roles" {
  value = { for key, role in aws_iam_role.release : key => role.arn }
}
