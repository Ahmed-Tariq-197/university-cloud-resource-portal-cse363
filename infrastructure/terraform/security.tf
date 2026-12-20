
# Security Group for the single portal EC2 instance.
# - TCP 80 is public for HTTP delivery in the current MVP (HTTPS is not configured).
# - SSH (TCP 22) is disabled; administration will use AWS Systems Manager (SSM).
# - PostgreSQL port 5432 has NO inbound rule and is never published by Compose.

resource "aws_security_group" "portal_web" {
  name        = var.security_group_name
  description = "CSE363 University Cloud Portal web security group (HTTP 80 public, SSM administration, no DB port 5432)"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "Public HTTP access to Flask/Gunicorn MVP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  # No inbound SSH rule. Use AWS Systems Manager Session Manager instead.
  # No inbound PostgreSQL rule; database remains internal to Docker Compose.

  # Outbound traffic allows package/image pulls (Docker, AL2023 dnf),
  # SSM connectivity, and S3 API calls.
  egress {
    description = "Allow outbound traffic for OS updates, Docker image pulls, SSM, and S3 API access"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = var.security_group_name
  }
}
