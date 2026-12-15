variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "ami_id" {
  description = "Amazon Linux 2023 AMI"
  type        = string
  default     = "ami-0f293769d5acd59b0"
}

variable "instance_type" {
  description = "Coordinator EC2 instance type"
  type        = string
  default     = "t2.medium"
}

variable "key_name" {
  description = "Existing AWS Academy EC2 key pair"
  type        = string
  default     = "vockey"
}

variable "subnet_id" {
  description = "Existing public subnet for Coordinator"
  type        = string
  default     = "subnet-0199c3267fb7447d2"
}

variable "security_group_id" {
  description = "Coordinator security group"
  type        = string
  default     = "sg-0017c4fd46c4d8759"
}

variable "project_repository" {
  description = "Git repository URL"
  type        = string
  default     = "https://github.com/yelizarovaliza/Cloud-capstone.git"
}

variable "project_branch" {
  description = "Git branch to deploy"
  type        = string
  default     = "milestone-5"
}

variable "coordinator_port" {
  description = "Coordinator API port"
  type        = number
  default     = 8000
}