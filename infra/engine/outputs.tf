output "workflow_arn" { value = aws_sfn_state_machine.eod.arn }
output "scanner_arn" { value = aws_lambda_function.scanner.arn }
output "scanner_log_group" { value = aws_cloudwatch_log_group.scanner.name }
output "schedule_arn" { value = aws_scheduler_schedule.eod.arn }
output "schedule_timezone" { value = aws_scheduler_schedule.eod.schedule_expression_timezone }
output "schedule_enabled" { value = var.enable_schedule }
output "owner_write_enabled" { value = var.enable_owner_tag_write }
output "policy_manifest_key" { value = "${var.poc_id}/policies/active.json" }
