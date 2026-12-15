
output "vpc_id" {
  description = "Reused AWS Academy project VPC"
  value       = data.aws_vpc.existing.id
}

output "coordinator_public_subnet_id" {
  description = "Existing public subnet for Coordinator"
  value       = data.aws_subnet.coordinator.id
}

output "private_subnet_id" {
  description = "Existing private subnet for Shards"
  value       = data.aws_subnet.shards.id
}

output "private_route_table_id" {
  description = "Existing route table associated with the private Shards subnet"
  value       = data.aws_route_table.shards.id
}

output "coordinator_security_group_id" {
  description = "Coordinator Security Group ID"
  value       = aws_security_group.coordinator.id
}

output "shards_security_group_id" {
  description = "Shards Security Group ID"
  value       = aws_security_group.shards.id
}
