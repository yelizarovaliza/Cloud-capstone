output "coordinator_instance_id" {
  description = "Coordinator EC2 instance ID"
  value       = aws_instance.coordinator.id
}

output "coordinator_public_ip" {
  description = "Coordinator public IPv4 address"
  value       = aws_instance.coordinator.public_ip
}

output "coordinator_public_dns" {
  description = "Coordinator public DNS name"
  value       = aws_instance.coordinator.public_dns
}

output "coordinator_api_url" {
  description = "Coordinator API base URL"
  value       = "http://${aws_instance.coordinator.public_ip}:${var.coordinator_port}"
}