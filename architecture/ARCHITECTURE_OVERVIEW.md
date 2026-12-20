# Deployed AWS Architecture Overview

- **Editable source:** `aws_deployed_architecture.mmd`
- **Vector diagram:** `aws_deployed_architecture.svg`
- **Raster diagram:** `aws_deployed_architecture.png`

## Verified deployment topology

This public overview uses placeholders. Account-specific values and historical evidence are retained separately in the private academic submission archive and are not part of this public repository.

1. **VPC and subnets** (`10.0.0.0/16`, `<AWS_REGION>`):
   - **Public subnet** (`10.0.1.0/24`, `us-east-1a`): associated with the public route table (`10.0.0.0/16 → local`, `0.0.0.0/0 → Internet Gateway`). Hosts the portal EC2 instance.
   - **Private subnet** (`10.0.2.0/24`, `us-east-1a`): associated with the private route table (`10.0.0.0/16 → local` only). Tagged as reserved and empty. **PostgreSQL is not deployed here**, and there is **no NAT Gateway**.
   - **Main route table:** created automatically with the VPC. Routes: `10.0.0.0/16 → local` only. No name tag, and no association with either designed subnet (its association is the VPC-level `Main` one).
   - **Route-table count: three records.** Two are explicitly associated with the two designed subnets (public and private). The third is the automatic main table. The diagram shows the two designed tables; the main table is described here.

2. **Compute and container stack** (`<EC2_INSTANCE_ID>`):
   - `t3.medium` (2 vCPU, 3835 MiB RAM), Amazon Linux 2023. Private IP `<PRIVATE_IP>`; the public IPv4 is ephemeral and changes after stop/start.
   - Security group `portal-web`: inbound **TCP 80 (`0.0.0.0/0`) only**; TCP 22 (SSH) and TCP 5432 (PostgreSQL) are not permitted. Administration uses AWS Systems Manager Session Manager.
   - Two Docker Compose containers cooperate over the internal bridge network `portal-net`: `cloud-portal-web-1` (Flask 3 + Gunicorn, `uid=10001(portal)`) and `cloud-portal-db-1` (`postgres:16-alpine`, internal `5432/tcp` unpublished, Alembic `9c4d1e7a3b2f`).

3. **Persistence, backups and object storage:**
   - **PostgreSQL persistence (EBS):** encrypted 10 GiB `gp3` data volume (`<DATA_VOLUME_ID>`), attached as `/dev/sdf` and seen by the guest as an NVMe device, formatted `ext4`, mounted at `/mnt/ebs-pgdata` and bind-mounted to `/var/lib/postgresql/data` through `compose.ec2.yaml`. EBS snapshots are retained as restore points.
   - **Attachments and access (S3 + IAM):** private bucket `<S3_BUCKET_NAME>` (all four Public Access Block settings `true`, versioning `Enabled`, SSE `AES256`). Flask signs `boto3` S3 requests using the pre-provisioned `LabInstanceProfile` (`LabRole`) credentials through IMDSv2 (`HttpTokens=required`, `HopLimit=2`), issuing 300-second presigned GET URLs so anonymous direct bucket URLs return HTTP 403.

## Terraform scope

`infrastructure/terraform/` holds the configuration definitions only. It is not proof that Terraform originally created all existing infrastructure: the saved plan was a refresh of existing resources. The state file and plan binaries are excluded from this public release, and no `terraform apply` or `destroy` was run.
