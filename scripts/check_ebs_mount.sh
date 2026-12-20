#!/usr/bin/env bash
# check_ebs_mount.sh — EBS mount guard (R4 safety).
#
# When PGDATA_HOST_BIND is configured (EC2/EBS mode) the EBS filesystem MUST
# actually be mounted at its parent directory before PostgreSQL starts.
# Without this guard, Docker would silently create an empty PGDATA on the
# EC2 ROOT volume (fstab uses 'nofail'), breaking persistence and snapshots.
#
# Inputs : ENV_FILE (default .env) — read for PGDATA_HOST_BIND.
# Exit   : 0 = safe to start (local named-volume mode OR mount verified)
#          1 = EBS mode configured but NOT mounted (refuse to start)
set -euo pipefail

ENV_FILE="${ENV_FILE:-.env}"
MOUNTPOINT_CMD="${MOUNTPOINT_CMD:-mountpoint}"  # overridable for local tests

BIND=$(grep -E '^PGDATA_HOST_BIND=' "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r' || true)

if [ -z "$BIND" ]; then
  echo "PGDATA_HOST_BIND not set: local named-volume mode (EBS guard not applicable)."
  exit 0
fi

MP=$(dirname "$BIND")
if "$MOUNTPOINT_CMD" -q "$MP"; then
  echo "OK: '$MP' is a mounted filesystem; PGDATA at $BIND lives on EBS."
  exit 0
fi

echo "ERROR: PGDATA_HOST_BIND=$BIND but '$MP' is NOT a mountpoint." >&2
echo "Refusing to start PostgreSQL: containers would initialize an empty" >&2
echo "database on the EC2 root volume and EBS snapshots would stay empty." >&2
echo "Run scripts/mount_ebs.sh first (docs/AWS_DEPLOYMENT.md section 4)." >&2
exit 1
