# University Cloud Resource Management Portal

**CSE363 Cloud Computing — Alamein International University**

> **Bonus demo:** [CSE363 Project Bonus — AI Agent & MCP Integration (Gemini, Claude and Codex)](https://youtu.be/7406WFGlz50)
>
> **Repository privacy:** Academic submission reports and evidence are kept separately under the local `submission/` folder. They contain student identifiers and AWS resource/account details, so that folder is intentionally excluded from the public source repository.

A containerised **Flask 3 + Gunicorn + PostgreSQL 16** web application for simulated university laboratory bookings. Students browse a simulated inventory of lab servers, request a future UTC time window, attach an optional private file, and follow the decision. Administrators manage servers, approve or reject requests without double booking, create student accounts, force a password change on first login, and read student activity statistics.

> **Scope note.** The six server records (`lab-cpu-01`, `lab-cpu-02`, `lab-gpu-01`, `lab-mem-01`, `lab-legacy-01`, `lab-arm-01`) are **simulated inventory rows** in PostgreSQL. The portal does not start, stop or create EC2 instances for students. The AWS work is the hosting platform for the portal itself.

> **Repository contents.** This source repository contains the Flask application, Docker configuration, AWS infrastructure definitions, documentation, the optional MCP bonus implementation, and both test suites. Keep private academic reports/evidence outside GitHub; do not force-add the local `submission/` folder.

---

## 1. Project Overview

Shared laboratory hardware needs a booking record. Without one, a team cannot answer three simple questions: who holds a machine now, who asked for it next, and which student accounts are never used. A spreadsheet cannot stop two administrators from approving the same server for the same hour.

This project delivers a booking and inventory system:

- Students request a UTC window on a simulated lab server.
- Administrators approve or reject requests.
- PostgreSQL prevents overlapping approved bookings at the data layer.
- Attachments live in private object storage and are read through short-lived links.
- Student accounts can be created, disabled and reviewed by administrators.

The application was built in two phases. Phase 1 delivered the portal, the containers, the AWS network, EBS persistence and S3 attachments. Phase 2 added administrator student management, the first-login password change and student activity reporting.

**Technology stack:** Python 3.12, Flask 3, Gunicorn, SQLAlchemy 2, Alembic, PostgreSQL 16, Docker and Docker Compose, boto3, AWS EC2, EBS, S3, VPC, IAM (pre-provisioned Learner Lab role), Systems Manager, Terraform configuration definitions, pytest.

---

## 2. Features and User Workflows

### 2.1 Student workflow

1. Log in. An admin-created account has `must_change_password = true`; a global `before_request` guard sends it to `/change-password` and blocks every other portal URL.
2. Choose a server. The maintenance node shows a maintenance state and refuses the request form.
3. Enter a start and an end in UTC. The service rejects a start earlier than the current UTC time, an end that is not later than the start, an empty purpose, a maintenance server, and a window that collides with an approved booking. The comparison is timezone-aware UTC; a start equal to the current UTC instant is accepted.
4. Optionally attach one file: `.pdf`, `.txt`, `.csv`, `.png` or `.jpg`, maximum 5 MiB.
5. Read the status history. Cancel while the request is pending or approved.

### 2.2 Administrator workflow

1. Read the dashboard: system counts and eight SQL-aggregated student activity metrics.
2. Filter the queue by status, student, server and UTC date range.
3. Approve or reject. Approval writes a status event and a usage log. An overlapping approval fails with a friendly message, because PostgreSQL raises an exclusion violation.
4. Create a student on `/admin/users`. The server forces `role='student'`, normalises the e-mail for duplicate checks, and shows a random 16-character temporary password exactly once. Only the PBKDF2-SHA256 hash is stored.
5. Deactivate or reactivate. An inactive account gets 403 at login, loses its active sessions, and keeps its bookings, usage logs and attachments.

### 2.3 Application roles

The application roles are rows in `users.role`, enforced by `@admin_required` and `@student_required` on the server side, plus ownership checks in `app/student/routes.py`. A student who calls an admin URL receives 403, even with a valid session. These roles have no relation to AWS IAM.

---

## 3. Architecture Overview

The deployed MVP uses one EC2 instance and two Docker Compose services:

```text
Browser
  │ HTTP :80
  ▼
Internet Gateway
  ▼
Public subnet 10.0.1.0/24 (us-east-1a)
  ▼
Security group portal-web: TCP 80 only
  ▼
EC2 t3.medium, Amazon Linux 2023
  ├── web container: Flask 3 + Gunicorn, uid 10001, port 80
  └── db container: PostgreSQL 16, port 5432 internal only
        └── bind mount /mnt/ebs-pgdata/pgdata → /var/lib/postgresql/data
              └── encrypted 10 GiB gp3 EBS data volume
  └── boto3 → private, versioned, encrypted S3 bucket (300-second presigned GET)
  └── SSM Session Manager for administration (no SSH)
```

The private subnet `10.0.2.0/24` exists and is correct, but it hosts nothing. PostgreSQL is **not** in the private subnet; it runs as a container on the single EC2 instance. Port 5432 is not published on the host and has no security-group ingress. The design keeps the MVP small and avoids a NAT Gateway.

The editable diagram source is `architecture/aws_deployed_architecture.mmd`; the SVG and PNG are renderable copies. The text overview is `architecture/ARCHITECTURE_OVERVIEW.md`.

---

## 4. Prerequisites

| Tool or access | Version or range used | Why it is needed |
|---|---|---|
| Docker Desktop or Docker Engine | Docker 29.9.3 was used locally; Docker Engine 24+ is a practical minimum | Build and run the two containers |
| Docker Compose | v2.24+ (v5.7.0 was used locally) | The EC2 override uses the `!override` merge tag |
| Python | 3.12 (the image is `python:3.12-slim`; tests ran on Python 3.12.16) | Application runtime and tests |
| Python dependencies | Core and bonus dependencies are declared in `requirements.txt`, including MCP, HTTP client and LLM SDK dependencies. See the file for exact versions and ranges. | Flask, database, S3, MCP, AI Agent and tests |
| PostgreSQL | 16 (the `postgres:16-alpine` image) | Application database and test database |
| AWS CLI | v2 | Read-only AWS checks and deployment operations |
| AWS Academy Learner Lab | Active lab session with the pre-provisioned `LabInstanceProfile` / `LabRole` | AWS deployment and evidence capture |
| Terminal | Bash-compatible shell (Linux, macOS, WSL or Git Bash) | Scripts and commands in this document |
| Local environment file | A `.env` generated by the developer from `.env.example` | Local secrets and configuration; never committed |

No credential value is stored in this repository. The `.env` file is created locally and is excluded by `.gitignore` and `.dockerignore`.

---

## 5. Environment Configuration

Copy `.env.example` to `.env` and replace every placeholder. The important variables are:

| Variable | Purpose | Safe example or note |
|---|---|---|
| `SECRET_KEY` | Flask session signing key | Long random string; never reuse a public value |
| `FLASK_DEBUG` | Development debug flag | `0` outside local debugging |
| `POSTGRES_USER` | Database user | `portal` |
| `POSTGRES_PASSWORD` | Database password | Set locally; never commit |
| `POSTGRES_DB` | Database name | `cloud_portal` |
| `POSTGRES_HOST` | Database host | `db` inside Compose; `localhost` outside Docker |
| `PORT` | Port inside the web container | `80` |
| `WEB_PORT` | Host port for the web service | `80`, or `8080` if port 80 is busy |
| `STORAGE_BACKEND` | Attachment storage adapter | `local` for development, `s3` on EC2 |
| `S3_BUCKET` | Private attachment bucket | `<S3_BUCKET_NAME>` |
| `S3_REGION` | S3 region | `<AWS_REGION>` (the project uses `us-east-1`) |
| `PRESIGNED_URL_TTL_SECONDS` | Presigned GET lifetime | `300` |
| `MAX_UPLOAD_BYTES` | Upload limit | `5242880` (5 MiB) |
| `PGDATA_HOST_BIND` | EBS bind mount for PostgreSQL data | `/mnt/ebs-pgdata/pgdata` on EC2; leave unset locally |
| `SEED_ADMIN_EMAIL` | Seed administrator e-mail | Synthetic value only |
| `SEED_ADMIN_PASSWORD` | Seed administrator password | Set temporarily for seeding; never commit |
| `SEED_STUDENT_PASSWORD` | Seed student password | Set temporarily for seeding; never commit |
| `MCP_JWT_SECRET` | Short-lived in-app Agent token signing secret | Random value of at least 32 characters; never commit. |
| `MCP_API_TOKENS_JSON` | Maps external Claude/Codex tokens to user IDs, roles and scopes | Keep actual tokens only in `.env`; `.env.example` uses `{}`. |
| `MCP_INTERNAL_URL` | Internal web-to-MCP URL | `http://mcp:8001/mcp` on the private Compose network. |
| `MCP_HOST_PORT` | Host loopback port for MCP | `8001`; bind remains `127.0.0.1`, not `0.0.0.0`. |
| `MCP_ALLOWED_HOSTS` | MCP transport Host allow-list | Defaults allow the local host used by the ngrok host-header rewrite. Add public hostnames only for a direct reverse proxy. |
| `MCP_ALLOWED_ORIGINS` | Optional browser Origin allow-list | Keep empty for the server-to-server Claude/Codex demo unless a browser origin is explicitly needed. |
| `OPENAI_API_KEY` | API key for the in-app Agent's OpenAI-compatible provider | OpenAI key or Gemini API key when using Gemini's OpenAI-compatible endpoint; never commit. |
| `OPENAI_MODEL` | Model identifier for the selected provider | Must match a model enabled for the configured key. |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible API base URL | Gemini compatibility endpoint: `https://generativelanguage.googleapis.com/v1beta/openai/`. |

The application reads the provider key through `OPENAI_API_KEY` and passes `OPENAI_BASE_URL` and `OPENAI_MODEL` to the OpenAI-compatible client. The recorded in-app demo used Gemini through its OpenAI-compatible endpoint; no provider key is stored in this repository.

Rules:

- Never commit `.env`, `.env.*` (except `.env.example`), `.aws/`, access keys, session tokens, private keys or `.pem` files.
- On EC2, restrict the file: `chmod 600 .env`.
- The application refuses to start outside debug/test mode when `SECRET_KEY` is missing or still a known development placeholder.
- `STORAGE_BACKEND=s3` requires `S3_BUCKET`; the application fails at startup if it is empty.

---

## 6. Local Development Setup

```bash
cp .env.example .env
# Edit .env: set SECRET_KEY, POSTGRES_PASSWORD, SEED_ADMIN_PASSWORD,
# SEED_STUDENT_PASSWORD. Keep STORAGE_BACKEND=local for a laptop.
docker compose up -d --build
docker compose exec -T web flask db upgrade
docker compose exec -T web flask portal seed
curl -fsS http://127.0.0.1/healthz
```

Expected result: two containers are `Up (healthy)`, port 5432 is not published, and `/healthz` returns `{"status":"ok"}`. Open `http://127.0.0.1/` and log in with the seeded synthetic accounts.

If port 80 is busy, set `WEB_PORT=8080` in `.env` and open `http://127.0.0.1:8080/`.

To stop the local stack without deleting the database volume:

```bash
docker compose down
```

Do **not** add `-v` unless you intend to erase the local database.

---

## 7. Docker and Docker Compose

### 7.1 Image design

`Dockerfile` has two stages on `python:3.12-slim`:

- The builder installs `requirements.txt` into `/opt/venv`.
- The runtime stage installs `curl` for the health check, creates the non-root user `portal` (`uid=10001`), copies the code with `--chown`, sets `USER portal`, and starts Gunicorn with two workers.

`Dockerfile.baseline` is the single-stage root image with the Flask development server. It exists only for the measured comparison. The optimized image is **larger** than the baseline (330 MB against 306 MB locally) because it adds `curl` and a separate runtime layer, and its clean build was slower on 3 December 2026 (48.9 s against 39.8 s). The team kept it for the non-root runtime and the real WSGI server (Gunicorn instead of the Flask development server), and reports the measured result instead of claiming a size reduction. The hardened `.dockerignore` cut the build context from 719.34 MB to 16.05 kB on 10 December 2026; the earlier checkpoint build transferred 160.28 kB (baseline) and 4.95 kB (optimized).

### 7.2 Compose stack

`compose.yaml` defines `web`, `db`, and the optional CSE363 bonus `mcp` service on the bridge network `portal-net`:

| Setting | `web` | `mcp` | `db` |
|---|---|---|---|
| Image | `cloud-portal-web:latest` (built) | same application image | `postgres:16-alpine` |
| Ports | `${WEB_PORT:-80}:80` | `127.0.0.1:${MCP_HOST_PORT:-8001}:8001` | none published |
| Health check | `curl -fsS http://localhost/healthz` | `python -m bonus.healthcheck` (DB reachable + `/mcp` returns 401 without Bearer) | `pg_isready` |
| Depends on | `db: condition: service_healthy` | `db: condition: service_healthy` | — |
| Restart | `unless-stopped` | `unless-stopped` | `unless-stopped` |
| Storage | — | — | named volume locally; EBS bind mount on EC2 |

The bonus MCP port is bound only to host loopback. In the recorded demo, external clients reached it through ngrok HTTPS on standard port 443; the separate persistent EC2 reverse-proxy deployment path is documented in `BONUS_DEPLOYMENT_HANDOFF.md`. Full demo details are in Section 18.

`compose.ec2.yaml` replaces the named volume with `${PGDATA_HOST_BIND}:/var/lib/postgresql/data`. `scripts/check_ebs_mount.sh` runs before any start on EC2 and refuses to continue when the EBS volume is not mounted, so PostgreSQL cannot silently create a new database on the root disk.

### 7.3 Common Docker commands

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail 50 web
docker compose logs --tail 50 db
docker compose exec -T web flask db current
docker compose exec -T db pg_isready -U portal -d cloud_portal
docker compose down
```

On EC2, always include the override:

```bash
docker compose -f compose.yaml -f compose.ec2.yaml ps
docker compose -f compose.yaml -f compose.ec2.yaml logs --tail 50 web
```

---

## 8. Database Migrations

Alembic revisions in this project:

| Revision | Purpose |
|---|---|
| `2b0258b11c6b` | Initial schema: users, servers, booking requests, status events, usage logs, attachments; `btree_gist` exclusion constraint |
| `9c4d1e7a3b2f` | Phase 2 flags: `users.is_active`, `users.must_change_password` |

Commands:

```bash
# Apply all migrations
docker compose exec -T web flask db upgrade

# Show the current revision
docker compose exec -T web flask db current

# Show migration history
docker compose exec -T web flask db history
```

The expected head is `9c4d1e7a3b2f`. Do not run `flask db downgrade` on a database that holds evidence or production data without a verified backup. The test suite rebuilds the schema from the SQLAlchemy models for isolation; it does not migrate the production database.

The booking overlap rule is a PostgreSQL exclusion constraint:

```sql
ALTER TABLE booking_requests
  ADD CONSTRAINT ex_booking_no_approved_overlap
  EXCLUDE USING gist (
    server_id WITH =,
    tstzrange(start_time, end_time, '[)') WITH &&
  ) WHERE (status = 'approved');
```

`[)` makes adjacent windows legal: 09:00–12:00 and 12:00–15:00 do not collide. The future-start rule is an application-level check in `app/services/booking_service.py`; it is not a database constraint.

---

## 9. AWS Architecture

The deployed design uses the following resources. Identifiers are shown as placeholders.

| Layer | Component | Configuration |
|---|---|---|
| Region | AWS Region | `<AWS_REGION>` (`us-east-1` in the project) |
| Network | VPC | `10.0.0.0/16`, DNS support and hostnames enabled |
| Network | Public subnet | `10.0.1.0/24`, `us-east-1a`, auto-assign public IPv4, associated with the public route table |
| Network | Private subnet | `10.0.2.0/24`, `us-east-1a`, associated with the private route table, intentionally empty |
| Network | Internet Gateway | Attached to the VPC; public route `0.0.0.0/0 → IGW` |
| Network | Route tables | Three records: public, private, and the automatically created VPC main table. The private table has the VPC-local route only. No NAT Gateway. |
| Security | Security group `portal-web` | One inbound rule: TCP 80 from `0.0.0.0/0`. Egress: all. No TCP 22 and no TCP 5432 ingress. |
| Compute | EC2 instance | One `t3.medium`, Amazon Linux 2023, IMDSv2 required, hop limit 2 |
| Identity | `LabInstanceProfile` → `LabRole` | Pre-provisioned by the Learner Lab; keyless temporary credentials through IMDSv2 |
| Storage | Root EBS | 8 GiB `gp3`, encrypted, delete on termination |
| Storage | Data EBS | 10 GiB `gp3`, encrypted, `DeleteOnTermination=false`, mounted at `/mnt/ebs-pgdata` |
| Storage | S3 bucket | Private, versioning enabled, AES256 default encryption, Block Public Access 4/4 |
| Operations | AWS Systems Manager | Session Manager and Run Command over HTTPS 443; no SSH |

**Important facts preserved from the deployed MVP:**

- Exactly one EC2 instance.
- Flask and PostgreSQL run as two cooperating Docker Compose services on that EC2 instance.
- PostgreSQL is not in the private subnet.
- The private subnet is intentionally empty.
- PostgreSQL port 5432 is not host-published and has no public security-group ingress.
- The security group allows HTTP TCP 80 only.
- SSM is the administrative path; do not open SSH.
- Two custom route tables are explicitly associated with the two subnets, plus one automatically created main route table: three route-table records in total.
- The private route table has the VPC-local route only.
- No NAT Gateway exists.
- Root storage is 8 GiB and the separate EBS data volume is 10 GiB `gp3`.
- S3 is private, versioned, encrypted, and protected by Block Public Access.
- `LabRole` and `LabInstanceProfile` are pre-provisioned, not created by the team.

---

## 10. AWS Deployment Guide

> **Scope and honesty.** This section is a reproducible overview for a future authorized Learner Lab session. It is not a claim that these commands were run while this public release was prepared. Replace every `<PLACEHOLDER>` before use. Operations that create or run resources may incur AWS charges. The full step-by-step guide is in [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md).

The infrastructure sequence is:

1. Select AWS Region `<AWS_REGION>` (`us-east-1` in the project).
2. Create the custom VPC `10.0.0.0/16`.
3. Create the public subnet `10.0.1.0/24`.
4. Create the private subnet `10.0.2.0/24`.
5. Create and attach the Internet Gateway.
6. Create and associate the public route table.
7. Create and associate the private route table.
8. Understand the automatically created main route table.
9. Create the security group with TCP 80 only.
10. Launch one `t3.medium` EC2 instance with Amazon Linux 2023.
11. Attach the pre-provisioned `LabInstanceProfile`.
12. Create and attach the separate 10 GiB `gp3` EBS data volume.
13. Configure the EBS mount and safety guard.
14. Configure the private S3 bucket, versioning, encryption and Block Public Access.
15. Connect to EC2 through Systems Manager (no SSH).
16. Install Docker and Docker Compose.
17. Prepare the environment file securely.
18. Build and start the Compose stack.
19. Run database migrations.
20. Verify container health and the application HTTP response.
21. Run the read-only AWS checks.
22. Verify the application workflow.

Do not create IAM users, roles or policies. Do not open TCP 22. Do not publish TCP 5432. Do not add a NAT Gateway for this MVP. Do not place PostgreSQL in the private subnet.

---

## 11. Testing

### 11.1 Automated suite

The suite uses a disposable PostgreSQL 16 database whose name ends in `_test`. A collection-time guard refuses any other database name and refuses production-like hosts.

The Compose `db` service does not publish port 5432, so start a separate disposable PostgreSQL container on port 5439:

```bash
docker run -d --name cse363-test-db \
  -e POSTGRES_USER=portal -e POSTGRES_PASSWORD=devtest -e POSTGRES_DB=cloud_portal_test \
  -p 127.0.0.1:5439:5432 postgres:16-alpine

# Wait until PostgreSQL is ready.
docker exec cse363-test-db pg_isready -U portal -d cloud_portal_test

# Run all tests from the repository root (16 bonus + 89 PostgreSQL core tests).
TEST_DATABASE_URL=postgresql+psycopg2://portal:devtest@127.0.0.1:5439/cloud_portal_test \
  python -m pytest -q bonus_tests tests

# The MCP bonus unit tests are database-independent and can also run alone.
python -m pytest -q bonus_tests

# Remove the disposable test container when finished.
docker rm -f cse363-test-db
```

Expected combined result: **105 passed, 0 failed, 0 skipped** (89 core tests plus 16 database-independent bonus tests). The `bonus_tests/` suite can run without PostgreSQL; the `tests/` suite requires the disposable PostgreSQL database above. A GitHub Actions workflow runs both suites against a disposable PostgreSQL 16 service.

The booking tests include:

- `test_past_start_time_rejected` — a start earlier than the current UTC time is rejected.
- `test_future_start_time_accepted` — a future start is accepted.
- `test_start_time_equal_to_current_utc_accepted` — the boundary `start == now` is accepted.
- `test_end_time_not_after_start_rejected_at_service_level` — an end equal to or earlier than the start is rejected.
- `test_overlapping_approved_booking_blocked_at_service_level` — an approved overlap is rejected.
- `test_concurrent_approvals_exactly_one_wins` — two simultaneous approvals produce exactly one winner.

### 11.2 Compose and workflow checks

- `scripts/e2e_check.sh` exercises student login, booking creation, admin approval, role isolation and ownership isolation. It uses a future UTC window.
- `scripts/check_ebs_mount.sh` verifies the EBS mount guard.
- `scripts/aws_checks.sh` performs read-only AWS checks across EC2, EBS and S3.

### 11.3 T1–T8 summary

| Test | What it proves | Status |
|---|---|---|
| T1 | Reachability and a real student/admin workflow | VERIFIED |
| T2 | Two Compose services cooperate, with health checks and logs | VERIFIED |
| T3 | Data survives container recreation and instance stop/start | VERIFIED |
| T4 | S3 is private, versioned and presigned downloads expire | VERIFIED |
| T5 | EBS snapshot can be restored | VERIFIED |
| T6 | Network boundaries and IAM allow/deny both behave as designed | VERIFIED |
| T7 | CLI automation repeats across services | VERIFIED |
| T8 | A failure can be diagnosed and recovered | VERIFIED (with limitation) |

T8 limitation: recovery of a stopped database is verified (503 → 200 in 13.45 s, data intact). In the 16 December 2026 local check, `docker kill` of the web container did not auto-restart it; `docker compose up -d` restored it. The cause was not captured with `docker inspect`.

Historical academic evidence and signed submission documents are maintained outside the public source repository because they contain personal and AWS account/resource identifiers. The source-level tests and reproducible commands are included here.

---

## 12. Troubleshooting

The full troubleshooting guide is in [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md). The main entries are:

| Issue | Symptom | Safe diagnostic | Likely cause | Safe corrective action |
|---|---|---|---|---|
| Docker daemon not running | `docker compose` cannot connect | `docker info` | Docker Desktop or the Docker service is stopped | Start Docker Desktop or the Docker service |
| Compose services not healthy | `starting` or `unhealthy` for a long time | `docker compose ps`, `docker compose logs --tail 50 web db` | Database still initialising, health check failing, missing variable | Read the logs, fix the configuration, restart the affected service |
| Web cannot connect to PostgreSQL | Connection error to `db:5432`, `/healthz` 503 | `docker compose exec -T web python -c "import socket; socket.create_connection(('db',5432),5); print('ok')"` | `db` not healthy, wrong host name | Wait for the health check, confirm `POSTGRES_HOST=db`, restart web |
| Database health-check failure | `db` is `unhealthy` | `docker compose exec -T db pg_isready -U portal -d cloud_portal` | Wrong user or database, disk space, damaged data | Check logs and variables; restore from a verified backup if damaged |
| Missing or invalid environment variables | Startup error about `SECRET_KEY`, `S3_BUCKET` or database variables | `docker compose config --quiet`, `docker compose logs --tail 50 web` | `.env` missing or a placeholder not replaced | Copy `.env.example` to `.env` and fill the values |
| Alembic migration error | `flask db upgrade` fails or the revision is wrong | `flask db current`, `flask db history` | Database unreachable, partial migration, wrong revision | Confirm the connection and revision; take a backup before repair |
| EBS mount missing or incorrect | The mount guard fails | `findmnt /mnt/ebs-pgdata`, `lsblk`, `grep ebs-pgdata /etc/fstab` | Volume not attached, wrong mount point, UUID mismatch | Attach and mount the correct volume; never format a data volume |
| S3 access denied | Upload fails, log shows `AccessDenied` | `aws sts get-caller-identity`, `aws s3 ls s3://<S3_BUCKET_NAME>/ --recursive` | Missing profile, wrong bucket, missing permission | Confirm the profile and bucket; do not add a broad `s3:*` policy |
| Presigned URL expired | Download returns 403 | Request a fresh link; check `PRESIGNED_URL_TTL_SECONDS` | The 300-second lifetime elapsed | Request a new link; do not make the object public |
| HTTP 503 while the database is unavailable | `/healthz` returns 503 | `docker compose ps`, `docker compose logs --tail 50 db` | Database stopped or unhealthy | Start or restart the database service; do not delete the volume |
| Learner Lab credentials expired | `ExpiredToken` or authentication error | `aws sts get-caller-identity` | The lab session ended | Start a new lab session and refresh the credentials |
| EC2 public IP changed | The old address no longer responds | `aws ec2 describe-instances --instance-ids <EC2_INSTANCE_ID> --query 'Reservations[0].Instances[0].PublicIpAddress' --output text` | The public IPv4 is ephemeral | Read the new address; do not allocate an Elastic IP without approval |

---

## 13. Operations and Monitoring

- **Container health:** `docker compose ps` and the `/healthz` endpoint. `/healthz` performs a real database round-trip.
- **Logs:** `docker compose logs --tail 100 web` and `docker compose logs --tail 100 db`.
- **Resource use:** `docker stats --no-stream`.
- **EC2 health:** `aws ec2 describe-instance-status --instance-ids <EC2_INSTANCE_ID> --include-all-instances`.
- **Read-only AWS inventory:** `scripts/aws_checks.sh` and `scripts/cleanup_checklist.sh`.
- **Database readiness:** `docker compose exec -T db pg_isready -U portal -d cloud_portal`.
- **Cost view:** the Learner Lab console and Cost Explorer. Cost Explorer data is delayed and estimated; it is not an invoice.

No CloudWatch dashboard, metric filter or alarm was deployed in this MVP; `aws cloudwatch describe-alarms` returned no metric alarms. Monitoring is the health endpoint, container logs and EC2 status checks. A bounded load test with 10 concurrent clients showed the single host is comfortable for a classroom demo, not that it scales.

---

## 14. Backup and Recovery

Two independent backup paths exist:

1. **EBS snapshot** of the data volume, created by `scripts/backup.sh`. The script waits for `completed` before it returns.
2. **Logical dump** with `pg_dump` to a directory on the EBS volume, for example `/mnt/ebs-pgdata/backups/`.

```bash
VOLUME_ID=<DATA_VOLUME_ID> bash scripts/backup.sh
```

Restore drill:

```bash
bash scripts/restore_snapshot.sh <SNAPSHOT_ID> us-east-1a <EC2_INSTANCE_ID>
```

The restore script prints the safe manual order: stop Compose, unmount the old volume, detach it, create a volume from the completed snapshot, attach it, identify the real device, mount it **without formatting**, run the EBS guard, start Compose, and compare row counts. It never formats the restored volume and never deletes the old volume.

A container-level failure is simpler: restart the `db` service. The web service recovers after the database returns. If a container is stopped or killed manually, run `docker compose up -d` to restore it and check `/healthz`.

Do not run a restore or create a new snapshot during a documentation review.

---

## 15. Teardown and Cleanup

This section documents a safe sequence. **Do not run any cleanup command during a documentation review.** Deleting volumes, snapshots or S3 objects can permanently destroy data.

### 15.1 Stop the application containers

```bash
docker compose -f compose.yaml -f compose.ec2.yaml down
```

This stops and removes the containers and the Compose network. It keeps the EBS data and the named volume. Do **not** add `-v` unless you intend to erase the database.

### 15.2 Stop the EC2 instance

```bash
aws ec2 stop-instances --instance-ids <EC2_INSTANCE_ID>
```

Compute charges stop while the instance is stopped. EBS volumes, snapshots and S3 storage continue to incur charges.

### 15.3 Retain the EBS data volume

Keep the 10 GiB `gp3` data volume until the grade is published and the owner confirms that no restore is needed. The volume has `DeleteOnTermination=false`. Do not detach or delete it while PostgreSQL is running or the filesystem is mounted.

### 15.4 Retain snapshots

Keep the final snapshot until the project grade is published. Snapshots incur storage charges. Do not delete a snapshot until a newer verified restore point exists and the owner approves.

### 15.5 Retain S3 attachments

Keep the private bucket and its object versions during grading. The bucket is small and the cost is near zero. If deletion is later approved, remove all object versions and delete markers first, then delete the empty project bucket.

### 15.6 Resources that may continue to incur costs

- The EBS root volume and the 10 GiB data volume.
- EBS snapshots.
- S3 storage and requests.
- A running EC2 instance and its public IPv4 address.
- Any Elastic IP that was allocated (none is part of this design).

### 15.7 Resources that must not be deleted without explicit approval

- The VPC, subnets, route tables, Internet Gateway and security group.
- The EC2 instance, EBS volumes and snapshots.
- The S3 bucket and its objects.
- **Never delete `LabRole` or `LabInstanceProfile`.** They are pre-provisioned by the Learner Lab and cannot be recreated by the team.

`scripts/cleanup_checklist.sh` is read-only. It lists resources and prints manual steps; it deletes nothing. The human operator decides on any teardown after grading.

---

## 16. Security and IAM Limitations

### 16.1 Application security

- Passwords: PBKDF2-SHA256 with a per-user salt, verified through Werkzeug helpers.
- Sessions: Flask-Login, signed cookie, `SESSION_COOKIE_SECURE=0` because the endpoint is HTTP only.
- CSRF: Flask-WTF on every form; a missing token returns 400.
- Uploads: extension allow-list, 5 MiB limit, random UUID object name, metadata row committed after the object is stored, object deleted if the commit fails.
- Templates: auto-escaping on; no raw HTML from user input.
- Roles: `admin` and `student` are database rows enforced on the server by decorators and ownership checks. They are not IAM identities.

### 16.2 AWS identity and S3 permissions

The EC2 workload uses the pre-provisioned `LabInstanceProfile` → `LabRole` through IMDSv2. No access key is stored in code, environment files or images. The application's S3 adapter calls `PutObject`, `GetObject` and `DeleteObject` on object keys under `attachments/`. The bucket-level `ListBucket` action is not required by the running application; the read-only operations script uses it for inventory.

The IAM permission matrix is in [`docs/IAM_PERMISSION_MATRIX.md`](docs/IAM_PERMISSION_MATRIX.md). It separates the team/operator CLI, the EC2 workload using `LabRole`, and S3 access. In the lab environment, the instance can read IAM list metadata (`iam:ListUsers`, `iam:ListRoles`, `iam:ListAttachedRolePolicies`) and run S3 and EC2 describe calls; `organizations:DescribeOrganization` and `iam:CreateUser` are denied. Policy-document reads for the lab's customer-managed policies are denied for both the operator account and the EC2 role.

### 16.3 R3 status: met through the brief alternative — limitation recorded

R3 is **met through the alternative written in the brief**: the pre-provisioned `LabInstanceProfile`/`LabRole` is attached, credentials are keyless through IMDSv2, and `iam:CreateUser` is denied. The limitation is that `LabRole` has seven attached policies (three `VocLabPolicy*` plus SSM, EKS cluster, ECR read-only and EKS worker-node policies) and no inline policies, so it is broader than least privilege.

The Learner Lab refuses custom IAM creation and refuses to show the JSON of its own customer-managed policies. The operator profile and the EC2 instance role are separate identities; a policy-document denial for the operator account does not prove the EC2 role's permissions. This public release does not claim that the full `LabRole` permission set was inspected or that least privilege was fully verified. A least-privilege S3 policy is proposed in [`docs/IAM_PERMISSION_MATRIX.md`](docs/IAM_PERMISSION_MATRIX.md) and labelled **proposed, not applied**.

### 16.4 Other limitations

- HTTP only; no TLS certificate. The session cookie is not marked secure.
- One instance, one Availability Zone, one database container. No high availability.
- No NAT Gateway and no VPC endpoints. The private subnet is empty.
- No CloudWatch dashboard or alarm; `describe-alarms` returned no metric alarms.
- `LabRole` is broader than least privilege: seven managed policies, including EKS and ECR policies the application does not use.
- The public IPv4 address changes after stop/start.
- The future-start rule is an application-level check, not a database constraint.

---

## 17. Known Limitations and Future Improvements

### 17.1 Known limitations

1. HTTP only, no TLS certificate, so the session cookie is not marked secure.
2. No high availability: one instance, one Availability Zone, one database container. A host failure interrupts service until the snapshot restore path is used.
3. R3 is met through the brief alternative (pre-provisioned `LabRole` plus denied `iam:CreateUser`). Limitation: `LabRole` has seven managed policies, including EKS and ECR policies the application does not use, so it is broader than least privilege. The policy JSON cannot be read (explicit deny).
4. Billing detail is not available in the Learner Lab; cost figures are estimates, not invoices.
5. The public IPv4 changes when the instance stops.
6. The application roles are simple: two roles, no per-server delegation, no audit of administrator logins beyond the usage log.
7. Booking rules cover one resource at a time; there is no multi-server reservation and no recurring booking.
8. `scripts/check_ebs_mount.sh` prints a warning and continues when `PGDATA_HOST_BIND` is unset, which is the local named-volume mode. It is correct locally but would be safer if it failed closed on EC2 only.
9. The past-start rule is application-level. A direct SQL insert can still create a past-dated pending row; the database constraint remains focused on approved overlaps. Existing historical rows are not changed.
10. The exact EC2 launch date is not asserted in this public release.
11. The Terraform configuration is not proof that Terraform originally created all infrastructure; the saved plan was a refresh of existing resources. Terraform state and plan binaries are excluded.
12. The private subnet is empty on purpose. PostgreSQL is not in the private subnet.
13. A manual `docker kill` of the web container may not auto-restart it; run `docker compose up -d` to restore it and check `/healthz`.
14. Oversized upload: the 16 December 2026 browser observation (a connection-aborted page) is owner-reported and has no saved file. The automated test accepts either HTTP 413 or the message `exceeds the maximum size`.

### 17.2 Future improvements

1. Add TLS with an Application Load Balancer and an ACM certificate.
2. Move PostgreSQL into the private subnet and add a NAT Gateway or the needed VPC endpoints (SSM, ECR, S3).
3. Add a second Availability Zone and a second application instance.
4. Add per-faculty role delegation and an administrator audit log.
5. Add recurring bookings and multi-server reservations.
6. Add CloudWatch alarms and a dashboard in place of shell-based monitoring.
7. Add a database-level check for past start times to close the direct-SQL gap.
8. Add S3 lifecycle rules to prune old object versions and delete markers.
9. Add automated restore verification after each snapshot.

---

## 18. Optional CSE363 Bonus — AI Agent & MCP Integration

The optional 10-mark bonus is implemented as an additive extension. It does not replace or alter the core portal booking workflows, add database tables, or make real EC2 changes. The inventory remains simulated application data.

### 18.1 Architecture and transport

The Compose stack includes a third `mcp` service using the same image and existing Flask service layer. It exposes an authenticated MCP endpoint at `/mcp` using Streamable HTTP. The host binding is loopback-only (`127.0.0.1:8001`); PostgreSQL remains internal and unpublished. The in-portal Agent calls MCP across the private Compose network.

For the recorded external-client demonstration, the loopback MCP port is exposed through an **ngrok HTTPS tunnel** on the standard public HTTPS port 443. The verified demo URL is `https://panda-mystified-earful.ngrok-free.dev/mcp`. The tunnel must remain running while Claude and Codex connect. This is a temporary public tunnel to the local Docker host, not a claim that the bonus MCP container is permanently deployed behind an EC2 reverse proxy. The persistent EC2 reverse-proxy deployment procedure is documented separately in `BONUS_DEPLOYMENT_HANDOFF.md`.

- Architecture diagram: [`architecture/bonus_mcp_architecture.svg`](architecture/bonus_mcp_architecture.svg)
- Architecture preview: [`architecture/bonus_mcp_architecture.png`](architecture/bonus_mcp_architecture.png)
- Editable diagram source: [`architecture/bonus_mcp_architecture.mmd`](architecture/bonus_mcp_architecture.mmd)
- Ordered Windows PowerShell setup/test commands: [`BONUS_POWERSHELL_COMMANDS.md`](BONUS_POWERSHELL_COMMANDS.md)
- Step-by-step demo checklist: [`BONUS_DEMO_CHECKLIST.md`](BONUS_DEMO_CHECKLIST.md)
- Public deployment handoff: [`BONUS_DEPLOYMENT_HANDOFF.md`](BONUS_DEPLOYMENT_HANDOFF.md)

### 18.2 MCP tools

| Tool | Type | Inputs | Scope |
|---|---|---|---|
| `list_available_servers` | Read | Optional `query: string`, `min_cpu_cores: integer`, `min_ram_gb: integer`, `limit: integer` | Available inventory only; max 50 rows |
| `check_server_availability` | Read | `server_id: integer`, `start_time: string`, `end_time: string` | Requires timezone-aware ISO-8601 timestamps |
| `list_my_bookings` | Read | Optional `limit: integer` | Student's own bookings only; no user ID accepted |
| `create_booking_request` | Create | `server_id: integer`, `start_time: string`, `end_time: string`, `purpose: string` | Student only; creates a pending request via `booking_service` |
| `cancel_my_booking` | Update | `booking_id: integer` | Student only; ownership/status checked by `booking_service` |

Each MCP tool has a descriptive docstring and typed parameters. The in-app agent calls `list_tools()` at runtime, converts the returned schemas to model function tools, and runs a bounded tool-calling loop. An agent task can chain `list_available_servers` → `check_server_availability` → `create_booking_request` after it has the required future date, time zone and purpose.

### 18.3 Authentication and security

Every HTTP request reaching the MCP service requires `Authorization: Bearer <token>`. The Docker health probe runs inside the container and expects an unauthenticated probe to `/mcp` to receive HTTP 401; no unauthenticated MCP health URL is exposed. The app Agent receives a five-minute user-scoped HS256 token. Claude and Codex each receive an opaque API token mapped in `MCP_API_TOKENS_JSON` to an existing user ID, role and allowed scopes. The server checks current account activity and role through the application service layer on every request. Student write tools enforce the existing ownership and booking rules. Admin scope is read-only. Missing/invalid tokens return HTTP 401; secrets stay in `.env` and `.env.example` contains placeholders only.

### 18.4 Setup and verification

Follow [`BONUS_POWERSHELL_COMMANDS.md`](BONUS_POWERSHELL_COMMANDS.md) from the project root. It covers `.env` setup, local Compose build, health checks, unauthenticated/invalid-token 401 tests, token creation, SDK-based tool discovery, real-data read tests, optional create/cancel integration test, and Claude/Codex setup. No database migration or seed command is needed.

The optional command `python -m bonus.smoke_test --write-test` creates and immediately cancels a future test booking; it leaves a cancelled audit-history row. Do not run it against a database whose records you do not want changed.

### 18.5 Deployment boundary and demo

The recorded demo verified the in-app Agent's chained tool calls, Claude's custom connector, Codex's MCP connection/tool use, and HTTP 401 rejection for missing and invalid tokens. External clients used the same public ngrok HTTPS endpoint listed above; the local MCP listener remains bound to `127.0.0.1:8001`. The ngrok tunnel is temporary and must be active for live evaluation; do not describe it as a permanent EC2 reverse-proxy deployment. The optional persistent EC2 reverse-proxy path is documented in [`BONUS_DEPLOYMENT_HANDOFF.md`](BONUS_DEPLOYMENT_HANDOFF.md).

**Recorded demo video:** [Watch the CSE363 AI Agent & MCP demonstration](https://youtu.be/7406WFGlz50). Tokens and API keys must remain hidden in any additional recordings or screenshots.


## Repository layout

```text
app/                        Flask app factory, models, services, auth/student/admin routes and templates
bonus/                      Authenticated Streamable HTTP MCP server, scoped tokens, and dynamic agent loop
bonus_tests/                16 database-independent tests for the MCP agent, token and time validation
migrations/                 Alembic revisions (2b0258b11c6b initial + 9c4d1e7a3b2f Phase 2 flags)
tests/                      89 PostgreSQL-backed pytest tests (auth, RBAC, booking concurrency, S3, scripts, student management)
scripts/                    deploy, e2e_check, aws_checks, mount_ebs, check_ebs_mount, backup, restore, cleanup
infrastructure/terraform/   Terraform configuration definitions (state and plan files excluded)
architecture/               Mermaid/SVG diagrams for the tested MCP tunnel topology and AWS core deployment
docs/                       Public deployment, troubleshooting, testing and project-overview documents
.github/workflows/          GitHub Actions workflow for the 16 bonus + 89 core tests
Dockerfile / compose*.yaml  Multi-stage non-root app image + private PostgreSQL and optional loopback-only MCP service
```

## Documentation

- [Project overview](docs/PROJECT_OVERVIEW.md)
- [AWS deployment guide](docs/AWS_DEPLOYMENT.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Testing](docs/TESTING.md)
- [IAM permission matrix](docs/IAM_PERMISSION_MATRIX.md)
- [Architecture overview](architecture/ARCHITECTURE_OVERVIEW.md)
- [Bonus PowerShell commands](BONUS_POWERSHELL_COMMANDS.md)
- [Bonus demo checklist](BONUS_DEMO_CHECKLIST.md)
- [Bonus deployment handoff](BONUS_DEPLOYMENT_HANDOFF.md)
- [Bonus MCP architecture diagram](architecture/bonus_mcp_architecture.svg)

## License and academic use

This repository is a course project for CSE363 Cloud Computing at Alamein International University. It is shared for review and learning. The private academic submission contains the team roster, contribution log, signatures and evidence transcripts.
