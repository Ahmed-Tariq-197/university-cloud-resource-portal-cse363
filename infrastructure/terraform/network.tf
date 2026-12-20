
# VPC and Subnet Design (docs/ARCHITECTURE.md & docs/AWS_DEPLOYMENT.md)
# - Custom VPC 10.0.0.0/16 with DNS support and DNS hostnames enabled.
# - Public subnet 10.0.1.0/24 routes 0.0.0.0/0 -> Internet Gateway and maps
#   public IPv4 addresses on launch for direct HTTP access.
# - Private subnet 10.0.2.0/24 has an explicit route table with local VPC
#   traffic only (no IGW, no NAT Gateway) and remains empty in the MVP.

locals {
  # Convert each IPv4 CIDR's first and last addresses to 32-bit integers using
  # built-in Terraform >= 1.5 functions to enforce containment and non-overlap.
  # Wrapped in try() so malformed CIDR inputs fail cleanly via variable
  # validation rather than raising expression evaluation errors here.
  cidr_ranges = {
    for k, cidr in {
      vpc     = var.vpc_cidr
      public  = var.public_subnet_cidr
      private = var.private_subnet_cidr
      } : k => try({
        start = (
          tonumber(split(".", cidrhost(cidr, 0))[0]) * 16777216 +
          tonumber(split(".", cidrhost(cidr, 0))[1]) * 65536 +
          tonumber(split(".", cidrhost(cidr, 0))[2]) * 256 +
          tonumber(split(".", cidrhost(cidr, 0))[3])
        )
        end = (
          tonumber(split(".", cidrhost(cidr, -1))[0]) * 16777216 +
          tonumber(split(".", cidrhost(cidr, -1))[1]) * 65536 +
          tonumber(split(".", cidrhost(cidr, -1))[2]) * 256 +
          tonumber(split(".", cidrhost(cidr, -1))[3])
        )
    }, null)
  }

  public_in_vpc = try(
    local.cidr_ranges["public"].start >= local.cidr_ranges["vpc"].start &&
    local.cidr_ranges["public"].end <= local.cidr_ranges["vpc"].end,
    false
  )

  private_in_vpc = try(
    local.cidr_ranges["private"].start >= local.cidr_ranges["vpc"].start &&
    local.cidr_ranges["private"].end <= local.cidr_ranges["vpc"].end,
    false
  )

  subnets_non_overlap = try(
    local.cidr_ranges["public"].end < local.cidr_ranges["private"].start ||
    local.cidr_ranges["private"].end < local.cidr_ranges["public"].start,
    false
  )
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_name}-vpc"
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "${var.project_name}-igw"
  }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = var.public_subnet_cidr
  availability_zone       = var.availability_zone
  map_public_ip_on_launch = true

  lifecycle {
    precondition {
      condition     = startswith(var.availability_zone, var.aws_region)
      error_message = "availability_zone must belong to aws_region."
    }

    precondition {
      condition     = local.public_in_vpc
      error_message = "public_subnet_cidr must be contained within vpc_cidr."
    }

    precondition {
      condition     = local.subnets_non_overlap
      error_message = "public_subnet_cidr and private_subnet_cidr must not overlap."
    }
  }

  tags = {
    Name = "${var.project_name}-public"
    Tier = "public"
  }
}

resource "aws_subnet" "private" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = var.private_subnet_cidr
  availability_zone       = var.availability_zone
  map_public_ip_on_launch = false

  lifecycle {
    precondition {
      condition     = startswith(var.availability_zone, var.aws_region)
      error_message = "availability_zone must belong to aws_region."
    }

    precondition {
      condition     = local.private_in_vpc
      error_message = "private_subnet_cidr must be contained within vpc_cidr."
    }

    precondition {
      condition     = local.subnets_non_overlap
      error_message = "public_subnet_cidr and private_subnet_cidr must not overlap."
    }
  }

  tags = {
    Name = "${var.project_name}-private"
    Tier = "private-reserved-empty"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "${var.project_name}-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# Explicit private route table with local route only.
# Keeping this separate from the VPC main route table guarantees the private
# subnet cannot inherit an Internet Gateway route. No NAT Gateway is created.
resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "${var.project_name}-private-rt"
  }
}

resource "aws_route_table_association" "private" {
  subnet_id      = aws_subnet.private.id
  route_table_id = aws_route_table.private.id
}
