
# Persistent Storage Resources:
# 1. Separate 10 GiB gp3 EBS volume for PostgreSQL data (/mnt/ebs-pgdata/pgdata).
# 2. Existing private, versioned S3 bucket with Block Public Access enabled
#    for booking attachments.
#
# NOTE:
# The S3 bucket is managed outside Terraform because AWS Learner Lab
# explicitly denies s3:GetBucketObjectLockConfiguration.
# The bucket already exists and its security settings are verified.
# Terraform manages the bucket's individual configuration resources below.

# Align the EBS volume's Availability Zone with the public subnet hosting the EC2
# instance (rather than referencing aws_instance.portal.availability_zone directly,
# which would mark the volume for ForceNew replacement if the EC2 instance were
# ever replaced and collide with prevent_destroy = true). The attachment below
# also asserts an exact match against aws_instance.portal.availability_zone.
resource "aws_ebs_volume" "pgdata" {
  availability_zone = aws_subnet.public.availability_zone
  size              = var.data_volume_size_gb
  type              = "gp3"
  encrypted         = true

  tags = {
    Name    = "${var.project_name}-data"
    Purpose = "cloud-portal-db"
  }

  # Safe deletion behavior: prevent Terraform from destroying or replacing the
  # PostgreSQL data volume during routine stack changes or accidental destroy
  # commands. Before intentional teardown, take a snapshot (scripts/backup.sh),
  # stop Docker Compose, unmount /mnt/ebs-pgdata, and remove this safeguard only
  # after instructor/team approval.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_volume_attachment" "pgdata" {
  device_name  = var.data_volume_device_name
  volume_id    = aws_ebs_volume.pgdata.id
  instance_id  = aws_instance.portal.id
  force_detach = false

  lifecycle {
    precondition {
      condition     = aws_ebs_volume.pgdata.availability_zone == aws_instance.portal.availability_zone
      error_message = "EBS data volume Availability Zone must match the EC2 instance's actual Availability Zone."
    }
  }
}

# Existing S3 bucket: <S3_BUCKET_NAME>
# Bucket creation/lifecycle is intentionally managed outside Terraform.
# Do not delete or recreate this bucket.

resource "aws_s3_bucket_public_access_block" "attachments" {
  bucket = var.s3_bucket_name

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "attachments" {
  bucket = var.s3_bucket_name

  versioning_configuration {
    status = var.enable_s3_versioning ? "Enabled" : "Suspended"
  }
}

# Match the SSE-AES256 encryption used by app/services/s3_service.py without
# creating custom KMS keys (which Learner Lab restricts).
resource "aws_s3_bucket_server_side_encryption_configuration" "attachments" {
  bucket = var.s3_bucket_name

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
