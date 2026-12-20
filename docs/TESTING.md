# Testing Guide

## 1. Automated test suite

The suite uses a **real PostgreSQL 16** database, not SQLite. It needs a disposable database whose name ends in `_test`. A collection-time guard refuses any other database name and refuses production-like hosts.

The Compose `db` service does not publish port 5432, so start a separate disposable PostgreSQL container on port 5439:

```bash
docker run -d --name cse363-test-db \
  -e POSTGRES_USER=portal -e POSTGRES_PASSWORD=devtest -e POSTGRES_DB=cloud_portal_test \
  -p 127.0.0.1:5439:5432 postgres:16-alpine

# Wait until PostgreSQL is ready.
docker exec cse363-test-db pg_isready -U portal -d cloud_portal_test

# Run the complete suite from the repository root: 16 bonus + 89 core tests.
TEST_DATABASE_URL=postgresql+psycopg2://portal:devtest@127.0.0.1:5439/cloud_portal_test \
  python -m pytest -q bonus_tests tests

# The MCP bonus tests are database-independent and can run separately.
python -m pytest -q bonus_tests

# Remove the disposable test container when finished.
docker rm -f cse363-test-db
```

Expected combined result: **105 passed, 0 failed, 0 skipped** (16 bonus tests plus 89 core tests). The bonus suite can run independently without PostgreSQL. GitHub Actions runs both suites against a disposable PostgreSQL 16 service.

The test database is rebuilt from the SQLAlchemy models before every test, so the suite does not migrate or modify a production database. The database name must end in `_test`; the collection-time guard stops the run for any other name or a production-like host.

## 2. What the suites cover

- `bonus_tests/` (16 tests): dynamic MCP tool-loop behavior, token signing/verification, request identity, and booking-time validation.
- `tests/` (89 tests): Flask authentication, authorization, booking workflows, PostgreSQL constraints, S3/storage behavior, scripts and student management.

| Area | Test files | What is checked |
|---|---|---|
| Authentication | `tests/test_auth.py` | Login, logout, password hashing, inactive accounts |
| Authorization | `tests/test_authorization.py` | Student/admin role gates, ownership checks |
| Booking | `tests/test_booking.py` | Creation, validation, approval, rejection, cancellation, overlap, concurrency |
| CSRF | `tests/test_csrf.py` | Missing token rejected |
| Database guard | `tests/test_db_guard.py` | Destructive test setup refuses non-test databases |
| Security config | `tests/test_security_config.py` | Startup configuration guards |
| Storage | `tests/test_storage.py`, `tests/test_storage_s3.py` | Local adapter, S3 adapter with mocked boto3, upload limits |
| Admin servers | `tests/test_admin_servers.py` | Server CRUD and validation |
| Student management | `tests/test_student_management.py` | Create, deactivate, reactivate, forced password change |
| Student activity | `tests/test_student_activity.py` | Dashboard metrics and booking filters |
| Scripts | `tests/test_scripts.py` | Shell scripts present, LF line endings, safe AWS flags |

## 3. Booking validation tests

The booking tests include the five required behaviours:

- `test_past_start_time_rejected` — a start earlier than the current UTC time is rejected.
- `test_future_start_time_accepted` — a future start is accepted.
- `test_start_time_equal_to_current_utc_accepted` — the boundary `start == now` is accepted.
- `test_end_time_not_after_start_rejected_at_service_level` — an end equal to or earlier than the start is rejected.
- `test_overlapping_approved_booking_blocked_at_service_level` — an approved overlap is rejected.
- `test_concurrent_approvals_exactly_one_wins` — two simultaneous approvals produce exactly one winner.

The future-start rule is an application-level check in `app/services/booking_service.py`. It is not a database constraint; a direct SQL insert can still create a past-dated pending row.

## 4. Compose and workflow checks

```bash
# Start the local stack first.
docker compose up -d --build
docker compose exec -T web flask db upgrade
docker compose exec -T web flask portal seed

# End-to-end workflow (needs synthetic seed passwords in the environment).
STUDENT_PASSWORD=<synthetic> ADMIN_PASSWORD=<synthetic> bash scripts/e2e_check.sh

# EBS mount guard (EC2 only).
ENV_FILE=.env bash scripts/check_ebs_mount.sh

# Read-only AWS checks (EC2 only; needs an active lab session).
INSTANCE_ID=<EC2_INSTANCE_ID> S3_BUCKET=<S3_BUCKET_NAME> bash scripts/aws_checks.sh
```

`scripts/e2e_check.sh` uses a future UTC window. It checks student login, booking creation, admin approval, role isolation and ownership isolation.

## 5. T1–T8 summary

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

Detailed evidence transcripts and the final report are retained in the private academic submission archive and are intentionally excluded from this public repository.

## 6. What not to do

- Do not run the test suite against a database whose name does not end in `_test`.
- Do not run the test suite against a production or shared database.
- Do not create a snapshot, volume or S3 object just to repeat a historical test.
- Do not stop the production database container to repeat the failure test. Use the local stack.
