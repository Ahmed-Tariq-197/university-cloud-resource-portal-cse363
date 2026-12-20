variable "aws_region" {
  description = "AWS region where the Learner Lab infrastructure is deployed."
  type        = string
  default     = "us-east-1"

  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+$", var.aws_region))
    error_message = "aws_region must be a valid AWS region identifier (e.g. us-east-1)."
  }
}

variable "availability_zone" {
  description = "AWS Availability Zone for the public subnet, private subnet, EC2 instance, and EBS data volume."
  type        = string
  default     = "us-east-1a"

  validation {
    condition     = can(regex("^[a-z]{2}-[a-z]+-[0-9]+[a-z]$", var.availability_zone))
    error_message = "availability_zone must be a valid AWS Availability Zone (e.g. us-east-1a)."
  }
}

variable "project_name" {
  description = "Resource name prefix used for VPC, subnets, EC2 instance, and EBS volume tags."
  type        = string
  default     = "cse363-portal"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{1,30}[a-z0-9]$", var.project_name))
    error_message = "project_name must be 3-32 lowercase alphanumeric characters or hyphens."
  }
}

variable "project_tag" {
  description = "Value for the Project tag (kept as CSE363 to match scripts/backup.sh and scripts/aws_checks.sh)."
  type        = string
  default     = "CSE363"

  validation {
    condition     = length(trimspace(var.project_tag)) > 0
    error_message = "project_tag must not be empty."
  }
}

variable "environment" {
  description = "Deployment environment label (e.g. demo or staging)."
  type        = string
  default     = "demo"

  validation {
    condition     = contains(["demo", "dev", "staging"], var.environment)
    error_message = "environment must be one of: demo, dev, staging."
  }
}

variable "vpc_cidr" {
  description = "Canonical IPv4 CIDR block for the portal VPC (AWS allows /16 through /28)."
  type        = string
  default     = "10.0.0.0/16"

  validation {
    condition = (
      !strcontains(var.vpc_cidr, ":") &&
      can(regex("^(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])(\\.(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])){3}/(1[6-9]|2[0-8])$", var.vpc_cidr)) &&
      try(cidrhost(var.vpc_cidr, 0) == split("/", var.vpc_cidr)[0], false)
    )
    error_message = "vpc_cidr must be a valid canonical IPv4 CIDR block (octets 0-255, no host bits set, prefix /16 through /28, e.g. 10.0.0.0/16)."
  }
}

variable "public_subnet_cidr" {
  description = "Canonical IPv4 CIDR block for the public subnet hosting the EC2 instance (must be inside vpc_cidr)."
  type        = string
  default     = "10.0.1.0/24"

  validation {
    condition = (
      !strcontains(var.public_subnet_cidr, ":") &&
      can(regex("^(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])(\\.(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])){3}/(1[6-9]|2[0-8])$", var.public_subnet_cidr)) &&
      try(cidrhost(var.public_subnet_cidr, 0) == split("/", var.public_subnet_cidr)[0], false)
    )
    error_message = "public_subnet_cidr must be a valid canonical IPv4 CIDR block (octets 0-255, no host bits set, prefix /16 through /28, e.g. 10.0.1.0/24)."
  }
}

variable "private_subnet_cidr" {
  description = "Canonical IPv4 CIDR block for the reserved private subnet (empty in the current MVP, no IGW or NAT route; must be inside vpc_cidr and non-overlapping)."
  type        = string
  default     = "10.0.2.0/24"

  validation {
    condition = (
      !strcontains(var.private_subnet_cidr, ":") &&
      can(regex("^(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])(\\.(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])){3}/(1[6-9]|2[0-8])$", var.private_subnet_cidr)) &&
      try(cidrhost(var.private_subnet_cidr, 0) == split("/", var.private_subnet_cidr)[0], false)
    )
    error_message = "private_subnet_cidr must be a valid canonical IPv4 CIDR block (octets 0-255, no host bits set, prefix /16 through /28, e.g. 10.0.2.0/24)."
  }
}

variable "security_group_name" {
  description = "Name of the EC2 web security group (matches docs/ARCHITECTURE.md and scripts/deploy.sh)."
  type        = string
  default     = "portal-web"

  validation {
    condition     = length(trimspace(var.security_group_name)) > 0
    error_message = "security_group_name must not be empty."
  }
}

variable "allowed_ssh_cidr" {
  description = "Single authorized team canonical IPv4 host CIDR (/32) permitted for SSH (TCP 22). IPv6, 0.0.0.0/0, and non-canonical representations are rejected."
  type        = string

  validation {
    condition = (
      !strcontains(var.allowed_ssh_cidr, ":") &&
      can(regex("^(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])(\\.(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])){3}/32$", var.allowed_ssh_cidr)) &&
      try(cidrhost(var.allowed_ssh_cidr, 0) == split("/", var.allowed_ssh_cidr)[0], false) &&
      var.allowed_ssh_cidr != "0.0.0.0/0" &&
      !startswith(var.allowed_ssh_cidr, "0.0.0.0/")
    )
    error_message = "allowed_ssh_cidr must be a canonical IPv4 host CIDR ending in /32 with octets 0-255 (not IPv6, not 0.0.0.0/0, and not 0.0.0.0/32)."
  }
}

variable "instance_type" {
  description = "EC2 instance type for the single portal host (t3.medium in approved architecture/cost basis)."
  type        = string
  default     = "t3.medium"

  validation {
    condition     = contains(["t3.medium", "t3.small", "t3.micro"], var.instance_type)
    error_message = "instance_type must be one of the approved Learner Lab compatible types: t3.medium, t3.small, t3.micro."
  }
}

variable "ami_id" {
  description = "Optional explicit Amazon Linux 2023 AMI ID. Leave null to resolve via SSM Parameter Store, or supply a real AMI ID if ssm:GetParameter is unavailable."
  type        = string
  default     = null

  validation {
    condition     = var.ami_id == null || can(regex("^ami-[a-f0-9]{8,17}$", var.ami_id))
    error_message = "ami_id must be null or a valid AWS AMI ID starting with ami-."
  }
}

variable "ami_ssm_parameter_name" {
  description = "SSM Parameter Store path for the latest Amazon Linux 2023 x86_64 AMI when ami_id is null."
  type        = string
  default     = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"

  validation {
    condition     = startswith(var.ami_ssm_parameter_name, "/aws/service/ami-amazon-linux-latest/")
    error_message = "ami_ssm_parameter_name must reference an official /aws/service/ami-amazon-linux-latest/ parameter."
  }
}

variable "key_name" {
  description = "Optional name of an existing EC2 key pair in the Learner Lab account (e.g. vockey) for SSH access. No key pair resource is created."
  type        = string
  default     = null

  validation {
    condition     = var.key_name == null || length(trimspace(var.key_name)) > 0
    error_message = "key_name must be null or a non-empty existing EC2 key pair name."
  }
}

variable "instance_profile_name" {
  description = "Existing pre-provisioned IAM instance profile name in AWS Learner Lab. Never create IAM roles or instance profiles."
  type        = string
  default     = "LabInstanceProfile"

  validation {
    condition     = length(trimspace(var.instance_profile_name)) > 0
    error_message = "instance_profile_name must not be empty."
  }
}

variable "root_volume_size_gb" {
  description = "Size in GiB of the gp3 root EBS volume for Amazon Linux 2023 and Docker images."
  type        = number
  default     = 8

  validation {
    condition     = var.root_volume_size_gb >= 8 && var.root_volume_size_gb <= 30 && floor(var.root_volume_size_gb) == var.root_volume_size_gb
    error_message = "root_volume_size_gb must be an integer between 8 and 30 GiB."
  }
}

variable "data_volume_size_gb" {
  description = "Size in GiB of the separate gp3 EBS volume dedicated to PostgreSQL persistent data."
  type        = number
  default     = 10

  validation {
    condition     = var.data_volume_size_gb >= 10 && var.data_volume_size_gb <= 100 && floor(var.data_volume_size_gb) == var.data_volume_size_gb
    error_message = "data_volume_size_gb must be an integer between 10 and 100 GiB."
  }
}

variable "data_volume_device_name" {
  description = "EC2 API block device mapping name for the PostgreSQL data EBS volume (AL2023 Nitro exposes it as /dev/nvme1n1 or /dev/nvme2n1 inside the OS)."
  type        = string
  default     = "/dev/sdf"

  validation {
    condition     = can(regex("^/dev/(sd|xvd)[f-z]$", var.data_volume_device_name))
    error_message = "data_volume_device_name must be a valid non-root EBS device name such as /dev/sdf."
  }
}

variable "s3_bucket_name" {
  description = "Globally unique name for the private S3 bucket storing booking attachments. Local validation checks AWS S3 naming syntax rules, not global availability or account acceptance."
  type        = string

  validation {
    condition = (
      length(var.s3_bucket_name) >= 3 &&
      length(var.s3_bucket_name) <= 63 &&
      can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.s3_bucket_name)) &&
      !strcontains(var.s3_bucket_name, "..") &&
      !can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}$", var.s3_bucket_name)) &&
      !startswith(var.s3_bucket_name, "xn--") &&
      !startswith(var.s3_bucket_name, "sthree-") &&
      !startswith(var.s3_bucket_name, "amzn-s3-demo-") &&
      !endswith(var.s3_bucket_name, "-s3alias") &&
      !endswith(var.s3_bucket_name, "--ol-s3") &&
      !endswith(var.s3_bucket_name, ".mrap") &&
      !endswith(var.s3_bucket_name, "--x-s3") &&
      !endswith(var.s3_bucket_name, "--table-s3")
    )
    error_message = "s3_bucket_name must follow AWS S3 naming rules (3-63 lowercase letters/numbers/hyphens/single dots, start/end alphanumeric, no '..', not an IP address, and no reserved AWS prefixes or suffixes). Note: Terraform cannot verify global uniqueness offline."
  }
}

variable "enable_s3_versioning" {
  description = "Enable S3 object versioning for attachment recovery (required by project architecture)."
  type        = bool
  default     = true

  validation {
    condition     = var.enable_s3_versioning == true
    error_message = "enable_s3_versioning must remain true to satisfy R5 attachment versioning requirements."
  }
}
