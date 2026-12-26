output "scanner_arn" { value = aws_lambda_function.scanner.arn }
output "schedule_arn" { value = aws_scheduler_schedule.eod.arn }
output "schedule_enabled" { value = local.config.schedule.enabled }
output "owner_write_enabled" { value = false }
output "ecr_repository_url" { value = aws_ecr_repository.scanner.repository_url }
