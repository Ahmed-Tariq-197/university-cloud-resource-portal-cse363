# Project Overview — University Cloud Resource Management Portal

**Course:** CSE363 Cloud Computing · **Institution:** Alamein International University

## Purpose

The portal replaces informal lab booking by message, paper list or spreadsheet with a small web application. Students request a time window on a simulated lab server. Administrators approve or reject the request. PostgreSQL prevents overlapping approved bookings, so two administrators cannot approve the same server for the same hour.

The six server records (`lab-cpu-01`, `lab-cpu-02`, `lab-gpu-01`, `lab-mem-01`, `lab-legacy-01`, `lab-arm-01`) are **simulated inventory rows**. The portal does not start, stop or create EC2 instances for students.

## Main features

- Student server list, server detail, booking form, status history and cancellation.
- Optional attachment: `.pdf`, `.txt`, `.csv`, `.png` or `.jpg`, maximum 5 MiB.
- Administrator dashboard, booking queue with filters, approve/reject, server management.
- Student account creation with a one-time temporary password and a forced first-login password change.
- Account activation and deactivation with history preserved.
- Student activity reporting.
- PostgreSQL exclusion constraint for approved booking overlaps.
- Application-level future-start validation for new bookings.
- Private S3 attachments with 300-second presigned GET links.
- Keyless AWS access through the pre-provisioned Learner Lab instance profile.

## Technology stack

| Layer | Technology |
|---|---|
| Application | Python 3.12, Flask 3, Gunicorn, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 with `btree_gist` |
| Containers | Docker, Docker Compose v2.24+ |
| Object storage | Amazon S3 (private, versioned, AES256, Block Public Access) |
| Compute | Amazon EC2 `t3.medium`, Amazon Linux 2023 |
| Block storage | Amazon EBS `gp3` (8 GiB root, 10 GiB data) |
| Identity | Pre-provisioned `LabInstanceProfile` / `LabRole` through IMDSv2 |
| Administration | AWS Systems Manager Session Manager (no SSH) |
| Infrastructure definitions | Terraform configuration files |
| Tests | pytest against a disposable PostgreSQL 16 database |

## Architecture in one paragraph

One EC2 instance runs two Docker Compose services: a Flask/Gunicorn web container and a PostgreSQL 16 database container. The web container publishes port 80; the database port 5432 is internal to the Compose network and is not published on the host. PostgreSQL data lives on a separate encrypted 10 GiB `gp3` EBS volume. Attachments live in a private, versioned S3 bucket and are read through short-lived presigned URLs. The instance uses the pre-provisioned Learner Lab role, so no access key is stored in code or images. The private subnet is created and documented but intentionally empty; there is no NAT Gateway.

## Scope and honesty

- The inventory is simulated. The portal is not a cloud provisioning system.
- The deployed MVP uses one EC2 instance and one Availability Zone.
- HTTP only; no TLS certificate.
- R3 (IAM) is **met through the brief alternative**: the pre-provisioned `LabInstanceProfile`/`LabRole` is used, credentials are keyless through IMDSv2, and `iam:CreateUser` is denied. Limitation: `LabRole` has seven managed policies, including EKS and ECR policies the application does not use, so it is broader than least privilege. The Learner Lab also refuses to show its own customer-managed policy documents.
- Cost figures are estimates, not invoices.
- Private academic submission reports and evidence are retained separately from this public source repository because they contain student identifiers and AWS account/resource details.

## Where to read more

- [Root README](../README.md)
- [AWS deployment guide](AWS_DEPLOYMENT.md)
- [Troubleshooting](TROUBLESHOOTING.md)
- [Testing](TESTING.md)
- [Architecture overview](../architecture/ARCHITECTURE_OVERVIEW.md)
