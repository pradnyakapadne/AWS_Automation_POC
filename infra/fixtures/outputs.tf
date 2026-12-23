output "instance_id" { value = aws_instance.running.id }
output "root_volume_id" { value = aws_instance.running.root_block_device[0].volume_id }
output "unattached_volume_id" { value = aws_ebs_volume.unattached.id }
output "elastic_ip_allocation_id" { value = aws_eip.unassociated.id }
output "security_group_id" { value = aws_security_group.fixture.id }
output "poc_id" { value = var.poc_id }
output "fixture_id" { value = var.fixture_id }
