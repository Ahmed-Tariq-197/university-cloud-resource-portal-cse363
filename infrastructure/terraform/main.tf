# Shared lookups and local values for the CSE363 Cloud Resource Portal.

# Look up the latest Amazon Linux 2023 AMI only when var.ami_id is not
# explicitly supplied. Providing var.ami_id avoids SSM API calls during
# offline plans or if ssm:GetParameter is restricted in a Learner Lab session.
data "aws_ssm_parameter" "al2023_ami" {
  count = var.ami_id == null ? 1 : 0
  name  = var.ami_ssm_parameter_name
}

locals {
  effective_ami_id = var.ami_id != null ? var.ami_id : data.aws_ssm_parameter.al2023_ami[0].value
}
