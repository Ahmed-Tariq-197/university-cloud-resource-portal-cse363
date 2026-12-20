#!/usr/bin/env bash
# restore_snapshot.sh — rebuild the database volume from an EBS snapshot.
#
# T5 / R4 / R8 recovery path (SAFE MANUAL ORDER — PostgreSQL must be stopped
# and the EBS filesystem unmounted BEFORE detaching the old volume, or ext4 /
# PGDATA can be corrupted):
#   0. docker compose down  ->  1. umount /mnt/ebs-pgdata  ->  2. detach old volume
#   -> 3. create new volume from completed snapshot (this script, after CREATE)
#   -> 4. attach new volume (/dev/sdf -> NVMe in AL2023)
#   -> 5. identify real device with lsblk & mount WITHOUT formatting
#   -> 6. run scripts/check_ebs_mount.sh -> docker compose up (compose.ec2.yaml)
#   -> 7. verify restored PostgreSQL records against known pre-snapshot data.
#
# Inputs : SNAPSHOT_ID (snap-...), AZ (e.g. us-east-1a — MUST match the
#          target EC2 instance's AZ), optional INSTANCE_ID (verified against AZ).
# Safety : NEVER formats the restored volume; NEVER deletes the old volume;
#          detach/attach/unmount/mount remain manual (printed in safe order).
#          Only creates the restored volume after explicit 'CREATE' confirmation.
set -euo pipefail

SNAPSHOT_ID="${1:?Usage: restore_snapshot.sh <snap-...> <az> [instance-id]}"
AZ="${2:?Availability zone of the target instance, e.g. us-east-1a}"
INSTANCE_ID="${3:-}"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
MOUNT_POINT="${MOUNT_POINT:-/mnt/ebs-pgdata}"
APP_DIR="${APP_DIR:-/opt/cloud-portal}"

echo "== Pre-flight 1/2 — verifying snapshot $SNAPSHOT_ID in $REGION =="
if ! aws ec2 describe-snapshots \
  --snapshot-ids "$SNAPSHOT_ID" \
  --region "$REGION" \
  --query "Snapshots[0].{SnapshotId:SnapshotId,State:State,Progress:Progress,VolumeId:VolumeId,VolumeSizeGiB:VolumeSize,StartTime:StartTime}" \
  --output table; then
  echo "ERROR: Snapshot '$SNAPSHOT_ID' does not exist or could not be described in region '$REGION'." >&2
  exit 1
fi

SNAP_STATE=$(aws ec2 describe-snapshots \
  --snapshot-ids "$SNAPSHOT_ID" \
  --region "$REGION" \
  --query "Snapshots[0].State" --output text)
if [ "$SNAP_STATE" != "completed" ]; then
  echo "ERROR: Snapshot '$SNAPSHOT_ID' has state '$SNAP_STATE' (must be 'completed' before creating a volume)." >&2
  exit 1
fi
echo "OK: Snapshot $SNAPSHOT_ID is completed."

if [ -n "$INSTANCE_ID" ]; then
  echo
  echo "== Pre-flight 2/2 — verifying AZ match for instance $INSTANCE_ID =="
  if ! INSTANCE_AZ=$(aws ec2 describe-instances \
    --instance-ids "$INSTANCE_ID" \
    --region "$REGION" \
    --query "Reservations[0].Instances[0].Placement.AvailabilityZone" --output text); then
    echo "ERROR: Could not describe instance '$INSTANCE_ID' in region '$REGION'." >&2
    exit 1
  fi
  if [ -z "$INSTANCE_AZ" ] || [ "$INSTANCE_AZ" = "None" ]; then
    echo "ERROR: Instance '$INSTANCE_ID' has no Placement.AvailabilityZone." >&2
    exit 1
  fi
  if [ "$INSTANCE_AZ" != "$AZ" ]; then
    echo "ERROR: Requested AZ '$AZ' does not match instance '$INSTANCE_ID' AZ '$INSTANCE_AZ'." >&2
    echo "       An EBS volume can only attach to an EC2 instance in the same Availability Zone." >&2
    exit 1
  fi
  echo "OK: Instance $INSTANCE_ID is in $INSTANCE_AZ (matches requested AZ $AZ)."
  echo "Currently attached volumes on $INSTANCE_ID (identify your OLD data volume, NOT root):"
  aws ec2 describe-volumes \
    --filters "Name=attachment.instance-id,Values=$INSTANCE_ID" \
    --region "$REGION" \
    --query "Volumes[].{VolumeId:VolumeId,SizeGiB:Size,Type:VolumeType,Device:Attachments[0].Device,State:State}" \
    --output table
else
  echo
  echo "== Pre-flight 2/2 — INSTANCE_ID omitted; ensure target EC2 instance is in AZ $AZ =="
fi

echo
echo "== Step 0/7 — quiesce application, unmount, and detach OLD volume BEFORE attaching restored volume =="
echo "Run these on the EC2 host (never detach while PostgreSQL is running or mounted):"
echo "  cd $APP_DIR"
echo "  sudo docker compose -f compose.yaml -f compose.ec2.yaml down"
echo "  sudo umount $MOUNT_POINT"
echo "  mountpoint -q $MOUNT_POINT && echo 'STILL MOUNTED - STOP' || echo 'unmounted OK'"
echo "  lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT   # confirm old data device is unmounted"
echo
echo "Then detach the OLD data volume (KEEP it for rollback — NEVER delete it):"
echo "  aws ec2 detach-volume --volume-id <old-vol-id> --region $REGION"
echo "  aws ec2 wait volume-available --volume-ids <old-vol-id> --region $REGION"
echo "  (Note: detach old volume first because the restored snapshot shares the same ext4 UUID.)"

echo
echo "== Step 1/7 — create the restored gp3 volume from $SNAPSHOT_ID in $AZ =="
read -r -p "This creates a billable gp3 volume. Type 'CREATE' to continue: " confirm
[ "$confirm" = "CREATE" ] || { echo "Aborted by user."; exit 1; }

VOL_ID=$(aws ec2 create-volume \
  --snapshot-id "$SNAPSHOT_ID" \
  --availability-zone "$AZ" \
  --volume-type gp3 \
  --region "$REGION" \
  --tag-specifications "ResourceType=volume,Tags=[{Key=Name,Value=cloud-portal-db-restored},{Key=Project,Value=CSE363},{Key=Purpose,Value=cloud-portal-db}]" \
  --query VolumeId --output text)
echo "New restored volume: $VOL_ID"
aws ec2 wait volume-available --volume-ids "$VOL_ID" --region "$REGION"
echo "Volume $VOL_ID is available."

TARGET_INSTANCE="${INSTANCE_ID:-<instance-id>}"
echo
echo "== Steps 2-6/7 — attach, identify real device, mount WITHOUT formatting, guard, and start =="
echo "  # 2. Attach in AWS (/dev/sdf is the EC2 API device name; on Amazon Linux 2023 Nitro"
echo "  #    instances the OS exposes it as an NVMe device such as /dev/nvme1n1 or /dev/nvme2n1):"
echo "  aws ec2 attach-volume --volume-id $VOL_ID --instance-id $TARGET_INSTANCE --device /dev/sdf --region $REGION"
echo "  aws ec2 wait volume-in-use --volume-ids $VOL_ID --region $REGION"
echo
echo "  # 3. On the EC2 host, IDENTIFY the actual new EBS device before mounting:"
echo "  findmnt -no SOURCE /                                     # root partition (do NOT touch)"
echo "  lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINT     # locate unmounted 10G disk (e.g. nvme1n1)"
echo "  sudo blkid <actual-new-device>                           # confirm existing ext4 filesystem + label"
echo
echo "  # 4. Mount directly — NEVER run mkfs or format a restored snapshot volume!"
echo "  sudo mount <actual-new-device> $MOUNT_POINT"
echo "  mountpoint -q $MOUNT_POINT && echo 'mounted OK'"
echo "  ls -ld $MOUNT_POINT/pgdata && ls $MOUNT_POINT/pgdata     # expect uid 70, mode 700, PG_VERSION/base/"
echo
echo "  # 5. Verify /etc/fstab UUID matches 'sudo blkid -o value -s UUID <actual-new-device>'"
echo "  grep ebs-pgdata /etc/fstab"
echo
echo "  # 6. Run the EBS mount guard BEFORE starting PostgreSQL, then start with compose.ec2.yaml:"
echo "  cd $APP_DIR"
echo "  grep -q '^PGDATA_HOST_BIND=$MOUNT_POINT/pgdata\$' .env || echo 'Check PGDATA_HOST_BIND in .env!'"
echo "  ENV_FILE=.env bash scripts/check_ebs_mount.sh"
echo "  sudo docker compose -f compose.yaml -f compose.ec2.yaml up -d"
echo "  sudo docker compose -f compose.yaml -f compose.ec2.yaml ps"

echo
echo "== Step 7/7 — verification procedure (compare restored DB vs known pre-snapshot records) =="
echo "  [ ] Restored volume shows State=in-use: aws ec2 describe-volumes --volume-ids $VOL_ID --region $REGION"
echo "  [ ] scripts/check_ebs_mount.sh passed (exit 0) and docker inspect confirms Type=bind:"
echo "        sudo docker inspect -f '{{json .Mounts}}' cloud-portal-db-1"
echo "  [ ] Health endpoint returns 200 OK:"
echo "        curl -sf http://127.0.0.1/healthz"
echo "  [ ] Compare known pre-snapshot row counts and records against the restored PostgreSQL DB:"
echo "        sudo docker compose -f compose.yaml -f compose.ec2.yaml exec -T db psql -U portal -d cloud_portal -c 'SELECT count(*) AS servers FROM servers; SELECT count(*) AS bookings FROM booking_requests; SELECT count(*) AS attachments FROM attachments;'"
echo "        sudo docker compose -f compose.yaml -f compose.ec2.yaml exec -T db psql -U portal -d cloud_portal -c 'SELECT id, name, status FROM servers ORDER BY id;'"
echo "        sudo docker compose -f compose.yaml -f compose.ec2.yaml exec -T db psql -U portal -d cloud_portal -c 'SELECT id, student_id, server_id, status, start_time FROM booking_requests ORDER BY id DESC LIMIT 5;'"
echo "  [ ] Old volume (<old-vol-id>) remains preserved (detached, NOT deleted) until restore verification is signed off."
