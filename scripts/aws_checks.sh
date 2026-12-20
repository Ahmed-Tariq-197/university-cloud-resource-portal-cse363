#!/usr/bin/env bash
# aws_checks.sh — read-only AWS CLI operations for the Cloud Portal.
#
# Requirement R7: at least THREE meaningful AWS CLI operations across at least
# TWO AWS services. This script supports FIVE read-only checks across THREE
# services:
#   EC2   : instance metadata (Op 1) + system/instance status checks (Op 2)
#   EBS   : attached volumes (Op 3) + Project=CSE363 snapshots (Op 4)
#   S3    : bucket objects, versioning, and Block Public Access (Op 5)
#
# Inputs : optional INSTANCE_ID (auto-detected via EC2 IMDSv2 when run on EC2),
#          optional S3_BUCKET (export S3_BUCKET=... or source .env first).
# Output : human-readable report; exits 0 when all executed checks succeed
#          (missing optional inputs are clearly reported as skipped, not errors).
# Safety : strictly read-only (get/describe/list). No resource is created,
#          modified, or deleted, so this script is safe to run repeatedly.
set -euo pipefail

REGION="${AWS_DEFAULT_REGION:-us-east-1}"

# When run on the EC2 instance, the IMDSv2 token gives us our own instance id.
if [ -z "${INSTANCE_ID:-}" ] && command -v curl >/dev/null; then
  TOKEN=$(curl -s --connect-timeout 2 -X PUT "http://169.254.169.254/latest/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60" 2>/dev/null || true)
  if [ -n "${TOKEN:-}" ]; then
    INSTANCE_ID=$(curl -s --connect-timeout 2 -H "X-aws-ec2-metadata-token: $TOKEN" \
      http://169.254.169.254/latest/meta-data/instance-id 2>/dev/null || true)
  fi
fi
INSTANCE_ID="${INSTANCE_ID:-}"
S3_BUCKET="${S3_BUCKET:-}"

fail=0
executed_ops=0
skipped_ops=0
declare -A services_seen=()

run() { # service, label, then command...
  local service="$1"; shift
  local label="$1"; shift
  echo
  echo "=== $label ==="
  executed_ops=$((executed_ops + 1))
  services_seen["$service"]=1
  if ! "$@"; then
    echo "  [FAILED] $label"
    fail=1
  fi
}

echo "AWS CLI version : $(aws --version 2>&1)"
echo "Region          : $REGION"
echo "Caller identity : $(aws sts get-caller-identity --query Arn --output text 2>/dev/null || echo 'unavailable (no active AWS credentials in environment)')"

# --- Operations 1-3 (EC2 + attached EBS): require INSTANCE_ID ----------------
if [ -n "$INSTANCE_ID" ]; then
  # Operation 1 (EC2): describe our instance
  run "EC2" "1/5 EC2 describe-instances ($INSTANCE_ID)" \
    aws ec2 describe-instances --instance-ids "$INSTANCE_ID" --region "$REGION" \
    --query "Reservations[0].Instances[0].{State:State.Name,Type:InstanceType,Zone:Placement.AvailabilityZone,PublicIP:PublicIpAddress,SG:SecurityGroups[].GroupName,IAM:IamInstanceProfile.Arn}" \
    --output table

  # Operation 2 (EC2): status checks
  run "EC2" "2/5 EC2 instance status checks ($INSTANCE_ID)" \
    aws ec2 describe-instance-status --instance-ids "$INSTANCE_ID" --region "$REGION" \
    --include-all-instances --query "InstanceStatuses[0].{State:InstanceState.Name,System:SystemStatus.Status,Instance:InstanceStatus.Status}" \
    --output table

  # Operation 3 (EBS): volumes attached to the instance
  run "EBS" "3/5 EBS volumes attached to $INSTANCE_ID" \
    aws ec2 describe-volumes --filters "Name=attachment.instance-id,Values=$INSTANCE_ID" \
    --region "$REGION" \
    --query "Volumes[].{ID:VolumeId,SizeGiB:Size,Type:VolumeType,State:State,Device:Attachments[0].Device}" \
    --output table
else
  echo
  echo "=== SKIPPED (INSTANCE_ID missing) ==="
  echo "INSTANCE_ID is not set and EC2 IMDSv2 is unavailable."
  echo "Skipped checks:"
  echo "  - 1/5 EC2 describe-instances"
  echo "  - 2/5 EC2 describe-instance-status"
  echo "  - 3/5 EBS describe-volumes (attached to instance)"
  skipped_ops=$((skipped_ops + 3))
fi

# --- Operation 4 (EBS): project snapshots tagged Project=CSE363 --------------
run "EBS" "4/5 EBS snapshots (tag:Project=CSE363)" \
  aws ec2 describe-snapshots --owner-ids self \
  --filters "Name=tag:Project,Values=CSE363" \
  --region "$REGION" \
  --query "Snapshots[].[SnapshotId,VolumeId,State,StartTime,Description]" --output table

# --- Operation 5 (S3): objects, versioning, public access block --------------
if [ -n "$S3_BUCKET" ]; then
  run "S3" "5/5 S3 object listing (s3://$S3_BUCKET)" \
    aws s3 ls "s3://$S3_BUCKET" --recursive --region "$REGION"
  run "S3" "5/5b S3 versioning status ($S3_BUCKET)" \
    aws s3api get-bucket-versioning --bucket "$S3_BUCKET" --region "$REGION"
  run "S3" "5/5c S3 public access block ($S3_BUCKET)" \
    aws s3api get-public-access-block --bucket "$S3_BUCKET" --region "$REGION"
else
  echo
  echo "=== SKIPPED (S3_BUCKET missing) ==="
  echo "S3_BUCKET is not set in the shell environment (run: export S3_BUCKET=<bucket>)."
  echo "Skipped checks:"
  echo "  - 5/5  S3 object listing (aws s3 ls)"
  echo "  - 5/5b S3 versioning status (get-bucket-versioning)"
  echo "  - 5/5c S3 public access block (get-public-access-block)"
  skipped_ops=$((skipped_ops + 1))
fi

echo
services_list="none"
if [ "${#services_seen[@]}" -gt 0 ]; then
  services_list="${!services_seen[*]}"
fi
echo "Summary: executed_checks=$executed_ops, skipped_sections=$skipped_ops, services_checked=${#services_seen[@]} ($services_list)"
if [ "$executed_ops" -lt 3 ] || [ "${#services_seen[@]}" -lt 2 ]; then
  echo "NOTE: For full R7 grading evidence (>=3 operations across >=2 services), supply INSTANCE_ID and/or S3_BUCKET."
fi
if [ "$fail" -eq 0 ]; then
  echo "aws_checks: all executed commands succeeded"
else
  echo "aws_checks: at least one executed command failed (see above)"
fi
exit "$fail"
