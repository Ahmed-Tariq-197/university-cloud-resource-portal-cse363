#!/usr/bin/env bash
# deploy.sh — clone/update the repository on EC2 and (re)start the stack.
#
# Run this ON the EC2 host (Amazon Linux 2023). It performs NO AWS API
# calls; it only manages the local Docker stack.
#
# Steps:
#   1. Bootstrap Docker Engine (dnf) and the Compose v5.8.1 and buildx
#      CLI plugins from official Docker GitHub releases when missing or old.
#   2. Clone or pull the project repository (ownership-safe under /opt).
#   3. Verify .env exists and required variables are set.
#   4. EBS guard: refuse to start PostgreSQL unless PGDATA_HOST_BIND's
#      filesystem is really mounted (when EBS mode is configured).
#   5. Build, start, wait for health, migrate, seed.
#   6. Post-deployment verification (containers, /healthz, pg_isready).
#
# Safety: never deletes volumes, images, or AWS resources. Fails fast.
set -euo pipefail

REPO_URL="${REPO_URL:?Set REPO_URL to the git repository URL of the team}"
APP_DIR="${APP_DIR:-/opt/cloud-portal}"

echo "== 1/6 Docker bootstrap (Amazon Linux 2023) =="
if ! command -v docker >/dev/null; then
  sudo dnf update -y
  # The AL2023 repositories provide 'docker' and 'git', not
  # 'docker-compose-plugin'. The Compose plugin is installed below from the
  # official Docker GitHub release.
  sudo dnf install -y docker git
  sudo systemctl enable --now docker
  # Convenience for future shells only: group membership does NOT apply to
  # the current session, so this script uses $DOCKER below regardless.
  sudo usermod -aG docker "$USER" || true
fi
if ! command -v git >/dev/null; then
  sudo dnf install -y git
fi
# The AL2023 'docker' package ships buildx 0.12.1, but the current Compose
# release needs buildx 0.17 or later for 'compose build'. Install the
# Compose v5.8.1 and current buildx CLI plugins from the official Docker
# GitHub releases when missing or too old.
PLUGIN_DIR="/usr/local/lib/docker/cli-plugins"
if ! docker compose version >/dev/null 2>&1; then
  case "$(uname -m)" in
    x86_64|amd64) COMPOSE_ARCH="x86_64" ;;
    aarch64|arm64) COMPOSE_ARCH="aarch64" ;;
    *) echo "ERROR: unsupported architecture $(uname -m) for Docker Compose." >&2; exit 1 ;;
  esac
  sudo mkdir -p "$PLUGIN_DIR"
  sudo curl -fsSL \
    "https://github.com/docker/compose/releases/download/v5.8.1/docker-compose-linux-${COMPOSE_ARCH}" \
    -o "$PLUGIN_DIR/docker-compose"
  sudo chmod +x "$PLUGIN_DIR/docker-compose"
fi
BUILDX_OK=0
if docker buildx version >/dev/null 2>&1; then
  BUILDX_CUR="$(docker buildx version | sed -n 's/.*github\.com\/docker\/buildx v\{0,1\}\([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p' | head -n 1)"
  if [ -n "$BUILDX_CUR" ]; then
    BUILDX_MAJOR="${BUILDX_CUR%%.*}"
    BUILDX_MINOR="${BUILDX_CUR#*.}"
    if [ "$BUILDX_MAJOR" -gt 0 ] || [ "$BUILDX_MINOR" -ge 17 ]; then
      BUILDX_OK=1
    fi
  fi
fi
if [ "$BUILDX_OK" -ne 1 ]; then
  case "$(uname -m)" in
    x86_64|amd64) BUILDX_ARCH="amd64" ;;
    aarch64|arm64) BUILDX_ARCH="arm64" ;;
    *) echo "ERROR: unsupported architecture $(uname -m) for Docker buildx." >&2; exit 1 ;;
  esac
  sudo mkdir -p "$PLUGIN_DIR"
  sudo curl -fsSL \
    "https://github.com/docker/buildx/releases/download/v0.39.1/buildx-v0.39.1.linux-${BUILDX_ARCH}" \
    -o "$PLUGIN_DIR/docker-buildx"
  sudo chmod +x "$PLUGIN_DIR/docker-buildx"
fi
# Resolve a working docker invocation NOW (sudo works even before the new
# docker-group membership takes effect in a re-logged-in shell).
if docker info >/dev/null 2>&1; then
  DOCKER="docker"
elif sudo -n docker info >/dev/null 2>&1; then
  DOCKER="sudo docker"
  echo "NOTE: current user cannot reach the docker socket yet; using sudo."
  echo "      Re-login once to pick up the 'docker' group for interactive use."
else
  echo "ERROR: docker daemon is not reachable (is 'systemctl status docker' healthy?)." >&2
  exit 1
fi
$DOCKER --version
$DOCKER compose version
# !override merge tag in compose.ec2.yaml needs Compose v2.24+.
COMPOSE_MINOR=$($DOCKER compose version --short | sed -n 's/^v2\.\([0-9]\+\).*/\1/p')
if [ -n "${COMPOSE_MINOR:-}" ] && [ "$COMPOSE_MINOR" -lt 24 ]; then
  echo "ERROR: Docker Compose >= v2.24 is required (found $($DOCKER compose version --short))." >&2
  exit 1
fi

echo "== 2/6 Source code =="
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  # Create the app directory owned by the deploying user, then clone into
  # it: avoids 'git clone' failing on a root-owned /opt and avoids the
  # 'dubious ownership' problems of a root-owned repository.
  sudo mkdir -p "$APP_DIR"
  sudo chown "$(id -u):$(id -g)" "$APP_DIR"
  git clone "$REPO_URL" "$APP_DIR"
fi

echo "== 3/6 Environment file =="
cd "$APP_DIR"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created $APP_DIR/.env from the example."
  echo "EDIT IT NOW: SECRET_KEY (long random string), POSTGRES_PASSWORD,"
  echo "STORAGE_BACKEND=s3, S3_BUCKET, and PGDATA_HOST_BIND=/mnt/ebs-pgdata/pgdata"
  echo "(on EC2 with the EBS data volume). Then re-run this script."
  exit 1
fi
for var in SECRET_KEY POSTGRES_PASSWORD; do
  if ! grep -Eq "^${var}=.+" .env; then
    echo "ERROR: $var is empty or missing in $APP_DIR/.env." >&2
    exit 1
  fi
done

echo "== 4/6 Storage mode =="
if grep -Eq '^PGDATA_HOST_BIND=/' .env; then
  echo "EBS mode: PostgreSQL data bind-mounted from $(grep -E '^PGDATA_HOST_BIND=' .env | cut -d= -f2-)."
  ENV_FILE=.env bash scripts/check_ebs_mount.sh   # exits 1 unless actually mounted
  COMPOSE_FILES=(-f compose.yaml -f compose.ec2.yaml)
else
  echo "Local mode: named Docker volume for PostgreSQL data (not for EC2 demos)."
  COMPOSE_FILES=(-f compose.yaml)
fi

echo "== 5/6 Build and start =="
$DOCKER compose "${COMPOSE_FILES[@]}" build
$DOCKER compose "${COMPOSE_FILES[@]}" up -d

# Wait for the db healthcheck (bounded: 120 s) before touching the database.
DB_CID=$($DOCKER compose "${COMPOSE_FILES[@]}" ps -q db)
DEADLINE=$((SECONDS + 120))
while [ "$($DOCKER inspect -f '{{.State.Health.Status}}' "$DB_CID")" != "healthy" ]; do
  if [ "$SECONDS" -gt "$DEADLINE" ]; then
    echo "ERROR: db container did not become healthy within 120 s. Diagnostics:" >&2
    $DOCKER compose "${COMPOSE_FILES[@]}" ps >&2
    $DOCKER compose "${COMPOSE_FILES[@]}" logs --tail 40 db >&2
    exit 1
  fi
  echo "waiting for db..."; sleep 3
done
$DOCKER compose "${COMPOSE_FILES[@]}" exec -T web flask db upgrade
$DOCKER compose "${COMPOSE_FILES[@]}" exec -T web flask portal seed

echo "== 6/6 Verification =="
$DOCKER compose "${COMPOSE_FILES[@]}" ps
if curl -sf http://127.0.0.1/healthz >/dev/null; then
  echo "healthz: OK"
else
  echo "ERROR: /healthz failed. Diagnostics:" >&2
  $DOCKER compose "${COMPOSE_FILES[@]}" logs --tail 40 web >&2
  exit 1
fi
$DOCKER compose "${COMPOSE_FILES[@]}" exec -T db pg_isready -U portal >/dev/null && echo "postgres: ready"
BIND=$(grep -E '^PGDATA_HOST_BIND=' .env | cut -d= -f2- || true)
if [ -n "$BIND" ]; then
  echo "Persistence check (expect Type=bind for $BIND):"
  $DOCKER inspect -f '{{json .Mounts}}' "$DB_CID"
fi

echo
echo "Next: bash scripts/e2e_check.sh   (with STUDENT_PASSWORD/ADMIN_PASSWORD in the environment)"
echo "Public endpoint: http://<EC2 public IP>/"
echo "(Instance must use the portal-web security group: TCP 80 from Internet.)"
