
# Single EC2 instance hosting both Flask/Gunicorn and PostgreSQL containers
# via Docker Compose on an internal bridge network (portal-net).
# Uses the pre-provisioned LabInstanceProfile; no IAM role is created.

resource "aws_instance" "portal" {
  ami                         = local.effective_ami_id
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  vpc_security_group_ids      = [aws_security_group.portal_web.id]
  iam_instance_profile        = var.instance_profile_name
  key_name                    = var.key_name
  associate_public_ip_address = true

  # Install/enable SSM Agent at first boot.
  # Amazon Linux 2023 normally includes the agent; install it if missing.
  user_data = <<-EOF
    #!/bin/bash
    set -e
    if ! rpm -q amazon-ssm-agent >/dev/null 2>&1; then
      dnf install -y amazon-ssm-agent
    fi
    systemctl enable amazon-ssm-agent
    systemctl start amazon-ssm-agent
  EOF

  # IMDSv2 strictly required. Hop limit 2 supports the Docker bridge network
  # used by the Flask container to obtain instance-role credentials for S3.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_size           = var.root_volume_size_gb
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }

  tags = {
    Name = var.project_name
  }
}
