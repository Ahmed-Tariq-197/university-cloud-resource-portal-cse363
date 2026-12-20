# Troubleshooting Guide

This guide covers the common local and EC2 problems. Each entry gives the symptom, a safe diagnostic command, the likely cause and a safe corrective action. Do not run destructive commands by default.

> **Safety.** Do not delete volumes, snapshots or S3 objects to fix an application problem. Do not run `docker compose down -v` unless you intend to erase the database. Do not open SSH; use Systems Manager.

---

## 1. Docker daemon not running

- **Symptom:** `docker compose` fails with "Cannot connect to the Docker daemon" or "error during connect".
- **Safe diagnostic:** `docker info`
- **Likely cause:** Docker Desktop is not started, or the Docker service is stopped.
- **Safe corrective action:** Start Docker Desktop, or start the Docker service on Linux. Re-run `docker info`. Do not delete containers or volumes to fix a daemon problem.

## 2. Docker Compose services not becoming healthy

- **Symptom:** `docker compose ps` shows `starting` or `unhealthy` for a long time.
- **Safe diagnostic:** `docker compose ps` and `docker compose logs --tail 50 web db`
- **Likely cause:** The database is still initialising, the health check is failing, or a required environment variable is missing.
- **Safe corrective action:** Read the logs, fix the configuration, and restart only the affected service with `docker compose up -d <service>`. Do not remove volumes.

## 3. Web container cannot connect to PostgreSQL

- **Symptom:** The web logs show a connection error to `db:5432`, or `/healthz` returns 503.
- **Safe diagnostic:** `docker compose exec -T web python -c "import socket; socket.create_connection(('db',5432),5); print('ok')"`
- **Likely cause:** The `db` service is not healthy, the service name is wrong, or `POSTGRES_HOST` is not `db` inside Compose.
- **Safe corrective action:** Wait for the `db` health check, confirm `POSTGRES_HOST=db`, and restart the web service. Do not publish port 5432 to the host.

## 4. Database health-check failures

- **Symptom:** `docker compose ps` shows `db` as `unhealthy`.
- **Safe diagnostic:** `docker compose exec -T db pg_isready -U portal -d cloud_portal` and `docker compose logs --tail 50 db`
- **Likely cause:** Wrong database user or name, insufficient disk space, or a corrupted data directory.
- **Safe corrective action:** Check the logs and the environment variables. If the data directory is damaged, stop and restore from a verified snapshot or dump. Do not delete the volume.

## 5. Missing or invalid environment variables

- **Symptom:** The application exits at startup with a message about `SECRET_KEY`, `S3_BUCKET` or a database variable.
- **Safe diagnostic:** `docker compose config --quiet` and `docker compose logs --tail 50 web`
- **Likely cause:** `.env` is missing, a variable is empty, or a placeholder was not replaced.
- **Safe corrective action:** Copy `.env.example` to `.env` and fill the required values. Do not print secret values in logs or chat.

## 6. Alembic migration errors

- **Symptom:** `flask db upgrade` fails, or the current revision is not `9c4d1e7a3b2f`.
- **Safe diagnostic:** `docker compose exec -T web flask db current` and `docker compose exec -T web flask db history`
- **Likely cause:** The database is not reachable, a migration was partially applied, or the database is at a different revision.
- **Safe corrective action:** Confirm the database connection and the revision. Take a backup before any manual repair. Do not run `downgrade` on a database with evidence data without a verified backup.

## 7. EBS mount missing or incorrect

- **Symptom:** `scripts/check_ebs_mount.sh` fails, or PostgreSQL starts on the root disk.
- **Safe diagnostic:** `findmnt /mnt/ebs-pgdata`, `lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINT`, and `grep ebs-pgdata /etc/fstab`
- **Likely cause:** The volume is not attached, the mount point is wrong, or the fstab UUID does not match.
- **Safe corrective action:** Attach the correct data volume, mount it without formatting, verify the UUID, and re-run the guard. Never format a volume that contains PostgreSQL data.

## 8. S3 access denied

- **Symptom:** Uploads fail with "File storage is temporarily unavailable", and the web log shows an S3 `AccessDenied` code.
- **Safe diagnostic:** `aws sts get-caller-identity` on the instance, then `aws s3 ls s3://<S3_BUCKET_NAME>/ --recursive` (read-only).
- **Likely cause:** The instance profile is missing, the bucket name is wrong, or the role lacks the required object permission.
- **Safe corrective action:** Confirm the instance profile and bucket name. Do not create a broad `s3:*` policy. Record the denial and ask the instructor if the lab role is restricted.

## 9. Presigned URL expired

- **Symptom:** A download link returns 403 after it worked earlier.
- **Safe diagnostic:** Re-open the booking detail page and request a fresh download link; check `PRESIGNED_URL_TTL_SECONDS`.
- **Likely cause:** The 300-second presigned URL lifetime elapsed.
- **Safe corrective action:** Request a new link from the application. Do not make the object public.

## 10. HTTP 503 while the database is unavailable

- **Symptom:** `/healthz` returns 503 and the page cannot load data.
- **Safe diagnostic:** `docker compose ps`, `docker compose logs --tail 50 db`, and `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/healthz`
- **Likely cause:** The database container is stopped or unhealthy.
- **Safe corrective action:** Start or restart the database service and wait for the health check. The web service recovers after the database returns. Do not delete the database volume.

## 11. Learner Lab temporary credentials expired

- **Symptom:** AWS CLI calls return `ExpiredToken`, `InvalidClientTokenId` or an authentication error.
- **Safe diagnostic:** `aws sts get-caller-identity`
- **Likely cause:** The Learner Lab session ended or its temporary credentials expired.
- **Safe corrective action:** Start a new lab session and refresh the local credentials. Do not store the temporary credentials in the repository.

## 12. EC2 public IP changed after stop/start

- **Symptom:** The old `http://<PUBLIC_IP>/` address no longer responds.
- **Safe diagnostic:** `aws ec2 describe-instances --instance-ids <EC2_INSTANCE_ID> --query 'Reservations[0].Instances[0].PublicIpAddress' --output text`
- **Likely cause:** The instance uses an ephemeral public IPv4 address, which changes after stop/start.
- **Safe corrective action:** Read the new address and use it for the demonstration. Do not allocate an Elastic IP unless the instructor approves the cost.
