#!/usr/bin/env bash
# backup.sh — create an EBS snapshot of the portal's database volume.
#
# R4 / R8 recovery story: the snapshot is the restore point; restore_snapshot.sh
# (or the AWS Console) recreates a volume from it and mounts it in its place.
#
# Inputs : VOLUME_ID (e.g. vol-0123...) — REQUIRED, must be the DATA volume
#          (not the root volume).
#          Find it:
#            aws ec2 describe-volumes --filters Name=tag:Purpose,Values=cloud-portal-db
#            aws ec2 describe-volumes --filters Name=attachment.instance-id,Values=$INSTANCE_ID
# Effect : validates the volume exists, displays its details, and creates ONE
#          EBS snapshot (billable storage ~ $0.05/GB-month in us-east-1;
#          incremental after the first).
# Note   : EBS snapshots are crash-consistent. For an application-consistent
#          restore point, manually stop the Compose stack before running this
#          script (do NOT let backup.sh stop Docker automatically):
#            cd /opt/cloud-portal
#            docker compose -f compose.yaml -f compose.ec2.yaml down
#          Then run backup.sh, and restart with:
#            ENV_FILE=.env bash scripts/check_ebs_mount.sh
#            docker compose -f compose.yaml -f compose.ec2.yaml up -d
# Safety : creates one snapshot only; never stops Docker, unmounts volumes,
#          or deletes anything. Old snapshots are reviewed manually via
#          scripts/cleanup_checklist.sh.
set -euo pipefail

VOLUME_ID="${VOLUME_ID:?Set VOLUME_ID to the EBS data volume id (vol-...)}"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
STAMP=$(date -u +%Y%m%d-%H%M)
DESC="cloud-portal db backup $STAMP"

echo "== Validating EBS volume $VOLUME_ID in $REGION =="
if ! aws ec2 describe-volumes \
  --volume-ids "$VOLUME_ID" \
  --region "$REGION" \
  --query "Volumes[0].{ID:VolumeId,SizeGiB:Size,Type:VolumeType,AZ:AvailabilityZone,State:State,Instance:Attachments[0].InstanceId,Device:Attachments[0].Device,AttachState:Attachments[0].State}" \
  --output table; then
  echo "ERROR: EBS volume '$VOLUME_ID' does not exist or could not be described in region '$REGION'." >&2
  exit 1
fi

echo
echo "== Creating EBS snapshot for $VOLUME_ID =="
SNAP_ID=$(aws ec2 create-snapshot \
  --volume-id "$VOLUME_ID" \
  --description "$DESC" \
  --region "$REGION" \
  --tag-specifications "ResourceType=snapshot,Tags=[{Key=Name,Value=cloud-portal-backup-$STAMP},{Key=Project,Value=CSE363}]" \
  --query SnapshotId --output text)
echo "Snapshot created: $SNAP_ID"

echo "Waiting for completion (progress is shown as a percentage)..."
aws ec2 wait snapshot-completed --snapshot-ids "$SNAP_ID" --region "$REGION"
aws ec2 describe-snapshots --snapshot-ids "$SNAP_ID" --region "$REGION" \
  --query "Snapshots[0].{Id:SnapshotId,State:State,Start:StartTime,Volume:VolumeId,Progress:Progress}" \
  --output table

echo
echo "Record this id in docs/evidence/aws/ as your restore point."
echo "Restore procedure: bash scripts/restore_snapshot.sh $SNAP_ID <az> [instance-id]"
