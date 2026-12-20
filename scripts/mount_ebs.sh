#!/usr/bin/env bash
# mount_ebs.sh — safely prepare the separate EBS data volume for PostgreSQL.
#
# Persistence path (R4):
#   EBS volume -> /mnt/ebs-pgdata (this script) -> compose bind mount -> PGDATA
#
# SAFETY RULES implemented below:
#   * NEVER formats a device that already contains a filesystem.
#   * Refuses to touch the root device or any device with a filesystem not
#     previously created by this script (checked via a label).
#   * Requires explicit confirmation before the one-time format.
#
# Inputs : EBS_DEVICE (e.g. /dev/xdvdf or /dev/nvme1n1) — the DATA volume,
#          NOT the root volume. Find it with:
#            lsblk; or aws ec2 describe-volumes --filters Name=attachment.instance-id,Values=i-...
#          MOUNT_POINT defaults to /mnt/ebs-pgdata, LABEL defaults to cloud-portal-pgdata.
set -euo pipefail

DEVICE="${EBS_DEVICE:?Set EBS_DEVICE to the data volume device path, e.g. /dev/xdvdf}"
MOUNT_POINT="${MOUNT_POINT:-/mnt/ebs-pgdata}"
LABEL="${LABEL:-cloud-portal-pgdata}"
FS_TYPE=ext4

echo "== EBS mount helper =="
echo "Device      : $DEVICE"
echo "Mount point : $MOUNT_POINT"

# --- Guard 1: device exists and is NOT the root device -----------------------
ROOT_SRC=$(findmnt -no SOURCE / )
if [ "$(realpath "$DEVICE")" = "$(realpath "$ROOT_SRC")" ]; then
  echo "ERROR: $DEVICE is the root volume. Aborting." >&2
  exit 1
fi
[ -b "$DEVICE" ] || { echo "ERROR: $DEVICE is not a block device. Check lsblk output." >&2; exit 1; }

# --- Guard 2: never format an existing filesystem -----------------------------
EXISTING_FS=$(blkid -o value -s TYPE "$DEVICE" 2>/dev/null || true)
if [ -n "$EXISTING_FS" ]; then
  EXISTING_LABEL=$(blkid -o value -s LABEL "$DEVICE" 2>/dev/null || true)
  if [ "$EXISTING_LABEL" = "$LABEL" ]; then
    echo "Filesystem ($EXISTING_FS, label $LABEL) already present: skipping format."
  else
    echo "ERROR: $DEVICE already has filesystem '$EXISTING_FS' (label '$EXISTING_LABEL'),"
    echo "       which was not created by this script. Refusing to modify it." >&2
    exit 1
  fi
else
  echo
  echo "WARNING: $DEVICE is unformatted. The next step creates a NEW $FS_TYPE filesystem."
  read -r -p "Type 'FORMAT' to confirm: " confirm
  [ "$confirm" = "FORMAT" ] || { echo "Aborted by user."; exit 1; }
  mkfs -t "$FS_TYPE" -L "$LABEL" "$DEVICE"
fi

# --- Mount --------------------------------------------------------------------
mkdir -p "$MOUNT_POINT"
if ! findmnt "$MOUNT_POINT" >/dev/null 2>&1; then
  mount "$DEVICE" "$MOUNT_POINT"
fi
echo "Mounted: $(findmnt -n "$MOUNT_POINT")"

# --- PostgreSQL data directory (bind-mounted into the db container) ----------
# postgres:16-alpine runs its server as uid 70 (the image's 'postgres' user);
# the bind-mounted directory must be writable by that uid. 700 + ownership is
# sufficient — never use permissive modes like 777 on a database directory.
mkdir -p "$MOUNT_POINT/pgdata"
chown 70:70 "$MOUNT_POINT/pgdata"
chmod 700 "$MOUNT_POINT/pgdata"

# --- Persistent fstab entry (by UUID, survives device renames) ---------------
UUID=$(blkid -o value -s UUID "$DEVICE")
if ! grep -q "UUID=$UUID" /etc/fstab; then
  echo "UUID=$UUID $MOUNT_POINT $FS_TYPE defaults,nofail 0 2" >> /etc/fstab
  echo "fstab entry added for UUID=$UUID"
else
  echo "fstab entry already present."
fi

echo
echo "Done. In .env set: PGDATA_HOST_BIND=$MOUNT_POINT/pgdata"
echo "Then start with the EBS override (deploy.sh does this automatically):"
echo "  bash scripts/check_ebs_mount.sh    # must pass (fstab uses 'nofail':"
echo "                                     # boot can succeed WITHOUT this mount)"
echo "  docker compose -f compose.yaml -f compose.ec2.yaml up -d"
