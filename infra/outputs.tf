output "scanner_arn" { value = aws_lambda_function.scanner.arn }
output "schedule_arn" { value = aws_scheduler_schedule.eod.arn }
output "schedule_enabled" { value = var.enable_schedule }
output "owner_write_enabled" { value = var.enable_owner_tag_write }
output "ecr_repository_url" { value = aws_ecr_repository.scanner.repository_url }
