# AWS credentials must NOT be hardcoded here.
# During manual Learner Lab deployment, configure temporary session credentials
# in the shell environment (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
# AWS_SESSION_TOKEN) or an external AWS CLI profile before running Terraform.

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = var.project_tag
      Application = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
