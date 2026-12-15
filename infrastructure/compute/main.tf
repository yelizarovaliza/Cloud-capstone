terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0, < 7.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

data "aws_subnet" "coordinator" {
  id = var.subnet_id
}

data "aws_security_group" "coordinator" {
  id = var.security_group_id
}

resource "aws_instance" "coordinator" {
  ami                         = var.ami_id
  instance_type               = var.instance_type
  key_name                    = var.key_name
  subnet_id                   = data.aws_subnet.coordinator.id
  vpc_security_group_ids      = [data.aws_security_group.coordinator.id]
  associate_public_ip_address = true

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    repository = var.project_repository
    branch     = var.project_branch
    port       = var.coordinator_port
  })

  user_data_replace_on_change = false

  root_block_device {
    volume_size           = 12
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  monitoring = false

  tags = {
    Name        = "CloudCapstone-Coordinator"
    Project     = "CloudCapstone"
    Component   = "Coordinator"
    Environment = "AWS-Academy"
  }
}