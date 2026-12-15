
variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "existing_vpc_id" {
  description = "Existing AWS Academy project VPC ID"
  type        = string
  default     = "vpc-057bb69fb1876c504"
}

variable "existing_public_subnet_id" {
  description = "Existing public subnet for the Coordinator"
  type        = string
  default     = "subnet-0199c3267fb7447d2"
}

variable "existing_private_subnet_id" {
  description = "Existing private subnet for Shards"
  type        = string
  default     = "subnet-03613aeb937007d51"
}

variable "coordinator_port" {
  description = "Coordinator API port"
  type        = number
  default     = 8000
}

variable "shard_port" {
  description = "Shard API port"
  type        = number
  default     = 8000
}

variable "coordinator_client_cidr" {
  description = "Public IPv4 CIDR allowed to access the Coordinator API"
  type        = string

  validation {
    condition     = can(cidrhost(var.coordinator_client_cidr, 0))
    error_message = "Provide a valid IPv4 CIDR, for example 203.0.113.10/32."
  }
}
