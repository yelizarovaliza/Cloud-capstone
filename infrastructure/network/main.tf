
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

# Reuse the existing AWS Academy project VPC and subnets.
data "aws_vpc" "existing" {
  id = var.existing_vpc_id
}

data "aws_subnet" "coordinator" {
  id = var.existing_public_subnet_id
}

data "aws_subnet" "shards" {
  id = var.existing_private_subnet_id
}

# Read the route table already associated with the private Shards subnet.
data "aws_route_table" "shards" {
  subnet_id = data.aws_subnet.shards.id
}

# Coordinator Security Group.
resource "aws_security_group" "coordinator" {
  name        = "CloudCapstone-Coordinator-SG"
  description = "Controls access to the Coordinator API"
  vpc_id      = data.aws_vpc.existing.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "CloudCapstone-Coordinator-SG"
  }
}

# Shards Security Group.
resource "aws_security_group" "shards" {
  name        = "CloudCapstone-Shards-SG"
  description = "Allows internal traffic between Coordinator and Shards"
  vpc_id      = data.aws_vpc.existing.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "CloudCapstone-Shards-SG"
  }
}

# Client access to the public Coordinator API.
resource "aws_vpc_security_group_ingress_rule" "coordinator_from_client" {
  security_group_id = aws_security_group.coordinator.id

  cidr_ipv4   = var.coordinator_client_cidr
  from_port   = var.coordinator_port
  to_port     = var.coordinator_port
  ip_protocol = "tcp"

  description = "Client access to Coordinator API"
}
# Client access to Grafana.
resource "aws_vpc_security_group_ingress_rule" "grafana_from_client" {
  security_group_id = aws_security_group.coordinator.id

  cidr_ipv4   = var.coordinator_client_cidr
  from_port   = 3000
  to_port     = 3000
  ip_protocol = "tcp"

  description = "Client access to Grafana"
}

resource "aws_vpc_security_group_ingress_rule" "ssh_from_client" {
  security_group_id = aws_security_group.coordinator.id

  cidr_ipv4   = var.coordinator_client_cidr
  from_port   = 22
  to_port     = 22
  ip_protocol = "tcp"

  description = "Temporary SSH access via EC2 Instance Connect"
}

# Shards can register and communicate with the Coordinator.
resource "aws_vpc_security_group_ingress_rule" "coordinator_from_shards" {
  security_group_id            = aws_security_group.coordinator.id
  referenced_security_group_id = aws_security_group.shards.id

  from_port   = var.coordinator_port
  to_port     = var.coordinator_port
  ip_protocol = "tcp"

  description = "Shard to Coordinator internal API"
}

# Coordinator can access the Shards API.
resource "aws_vpc_security_group_ingress_rule" "shards_from_coordinator" {
  security_group_id            = aws_security_group.shards.id
  referenced_security_group_id = aws_security_group.coordinator.id

  from_port   = var.shard_port
  to_port     = var.shard_port
  ip_protocol = "tcp"

  description = "Coordinator to Shards internal API"
}

# Shard replicas can communicate with one another.
resource "aws_vpc_security_group_ingress_rule" "shards_from_shards" {
  security_group_id            = aws_security_group.shards.id
  referenced_security_group_id = aws_security_group.shards.id

  from_port   = var.shard_port
  to_port     = var.shard_port
  ip_protocol = "tcp"

  description = "Shard replica communication"
}