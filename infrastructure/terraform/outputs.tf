
output "vpc_id" {
  description = "ID of the portal VPC."
  value       = aws_vpc.main.id
}

output "public_subnet_id" {
  description = "ID of the public subnet hosting the EC2 instance."
  value       = aws_subnet.public.id
}

output "private_subnet_id" {
  description = "ID of the reserved private subnet (empty in the current MVP)."
  value       = aws_subnet.private.id
}

output "internet_gateway_id" {
  description = "ID of the Internet Gateway attached to the VPC."
  value       = aws_internet_gateway.main.id
}

output "public_route_table_id" {
  description = "ID of the public route table (0.0.0.0/0 -> IGW)."
  value       = aws_route_table.public.id
}

output "private_route_table_id" {
  description = "ID of the private route table (local route only)."
  value       = aws_route_table.private.id
}

output "security_group_id" {
  description = "ID of the portal-web security group."
  value       = aws_security_group.portal_web.id
}

output "ec2_instance_id" {
  description = "ID of the single portal EC2 instance."
  value       = aws_instance.portal.id
}

output "ec2_availability_zone" {
  description = "Availability Zone of the EC2 instance and EBS data volume."
  value       = aws_instance.portal.availability_zone
}

output "ec2_public_ip" {
  description = "Current ephemeral public IPv4 address of the EC2 instance (changes on stop/start)."
  value       = aws_instance.portal.public_ip
}

output "ec2_public_dns" {
  description = "Public DNS name of the EC2 instance."
  value       = aws_instance.portal.public_dns
}

output "data_ebs_volume_id" {
  description = "ID of the 10 GiB gp3 EBS volume dedicated to PostgreSQL data."
  value       = aws_ebs_volume.pgdata.id
}

output "s3_bucket_name" {
  description = "Name of the existing private, versioned S3 bucket for booking attachments."
  value       = var.s3_bucket_name
}

output "s3_bucket_arn" {
  description = "ARN of the existing private S3 bucket for booking attachments."
  value       = "arn:aws:s3:::${var.s3_bucket_name}"
}

output "portal_http_url" {
  description = "HTTP endpoint for the current MVP (HTTPS is not configured)."
  value       = "http://${aws_instance.portal.public_ip}"
}
