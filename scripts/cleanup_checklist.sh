#!/usr/bin/env bash
# cleanup_checklist.sh — PRINT existing resources and the safe manual teardown
# order. This script is STRICTLY READ-ONLY: it never stops, detaches, or
# deletes any AWS or Docker resource.
#
# R8 requirement: inspect resources before removal; require instructor approval;
# protect pre-provisioned LabInstanceProfile / LabRole; never auto-delete.
# Inputs : INSTANCE_ID (optional, auto-detected on EC2), S3_BUCKET (optional).
set -euo pipefail
REGION="${AWS_DEFAULT_REGION:-us-east-1}"

if [ -z "${INSTANCE_ID:-}" ] && command -v curl >/dev/null; then
  TOKEN=$(curl -s --connect-timeout 2 -X PUT "http://169.254.169.254/latest/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60" 2>/dev/null || true)
  [ -n "${TOKEN:-}" ] && INSTANCE_ID=$(curl -s --connect-timeout 2 -H "X-aws-ec2-metadata-token: $TOKEN" \
    http://169.254.169.254/latest/meta-data/instance-id 2>/dev/null || true)
fi
INSTANCE_ID="${INSTANCE_ID:-}"
S3_BUCKET="${S3_BUCKET:-}"

echo "==================== WHAT EXISTS (READ-ONLY) ===================="
if [ -n "$INSTANCE_ID" ]; then
  echo "-- Instance-scoped: EC2 instance $INSTANCE_ID ($REGION)"
  aws ec2 describe-instances --instance-ids "$INSTANCE_ID" --region "$REGION" \
    --query "Reservations[0].Instances[0].{State:State.Name,Type:InstanceType,Zone:Placement.AvailabilityZone,PublicIP:PublicIpAddress}" \
    --output table || true
  echo "-- Instance-scoped: EBS volumes attached to $INSTANCE_ID"
  aws ec2 describe-volumes --filters "Name=attachment.instance-id,Values=$INSTANCE_ID" --region "$REGION" \
    --query "Volumes[].[VolumeId,Size,VolumeType,State,Attachments[0].Device]" --output table || true
else
  echo "-- Instance-scoped EC2 / attached-EBS checks SKIPPED (INSTANCE_ID not set and IMDSv2 unavailable)."
fi

echo "-- ACCOUNT-WIDE ($REGION): Elastic IPs in this AWS account (verify association before releasing any)"
aws ec2 describe-addresses --region "$REGION" \
  --query "Addresses[].[PublicIp,AllocationId,InstanceId]" --output table || true

echo "-- ACCOUNT-WIDE ($REGION): EBS snapshots owned by this AWS account (verify Project/Name tags before deleting any)"
aws ec2 describe-snapshots --owner-ids self --region "$REGION" \
  --query "Snapshots[].[SnapshotId,VolumeId,State,StartTime,Description]" --output table || true

if [ -n "$S3_BUCKET" ]; then
  echo "-- Bucket-scoped: S3 bucket $S3_BUCKET"
  aws s3api get-bucket-versioning --bucket "$S3_BUCKET" --region "$REGION" || true
  aws s3 ls "s3://$S3_BUCKET" --recursive --region "$REGION" || true
else
  echo "-- Bucket-scoped S3 check SKIPPED (S3_BUCKET not set in shell environment)."
fi

cat <<'EOF'

==================== SAFE MANUAL TEARDOWN ORDER ====================
Nothing above was modified or deleted.
Confirm with the instructor BEFORE deleting any project or shared lab resources.
Never delete resources you did not create in this project.

 1. Application data backup first (cheap to keep, expensive to lose):
      VOLUME_ID=<data-vol-id> bash scripts/backup.sh
 2. Stop the containers cleanly (keeps EBS PGDATA intact):
      docker compose -f compose.yaml -f compose.ec2.yaml down   # NEVER add `-v` unless erasing DB
 3. EC2 instance:
      aws ec2 stop-instances --instance-ids <i-...>           # stop between sessions
      aws ec2 terminate-instances --instance-ids <i-...>      # ONLY after instructor approval
 4. Elastic IP (only if you manually allocated one — billable while idle):
      aws ec2 release-address --allocation-id <eipalloc-...>
 5. EBS volumes:
      Confirm unmounted & detached, then delete ONLY volumes tagged Project=CSE363 /
      Name=cse363-portal-data (or cloud-portal-db-restored) that you created.
      Keep the FINAL snapshot until the project grade is published.
 6. S3 bucket:
      Keep the private bucket during grading (near-zero cost for small test files).
      When approved to delete: remove all object versions AND delete markers first,
      then delete the empty bucket (only your project bucket).
 7. Security groups / subnets / route tables / IGW / VPC:
      Verify nothing else in the account depends on them and obtain instructor
      approval before deleting VPC networking resources.

PROTECTED — NEVER DELETE:
  - LabInstanceProfile / LabRole (pre-provisioned by Learner Lab; cannot be recreated)
  - Any volume, snapshot, Elastic IP, bucket, or VPC resource not created by your team
EOF
