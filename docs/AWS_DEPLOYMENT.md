# AWS Deployment Guide

**Region:** `<AWS_REGION>` (`us-east-1` in the project)
**Target:** one EC2 `t3.medium` instance running two Docker Compose services, with PostgreSQL data on a separate encrypted EBS volume and attachments in a private S3 bucket.

> **Scope and honesty.** This guide is a reproducible sequence for a future authorized AWS Academy Learner Lab session. It is not a claim that these commands were run while this documentation package was prepared. Historical deployment evidence is retained in the private academic submission archive and is intentionally excluded from this public repository. Replace every `<PLACEHOLDER>` before use. Operations that create or run resources may incur AWS charges.

> **Do not create IAM users, roles or policies.** The Learner Lab provides `LabInstanceProfile` and `LabRole`. Do not delete them. Do not open SSH; use Systems Manager. Do not publish PostgreSQL port 5432.

---

## 1. Select the region

```bash
export AWS_REGION=us-east-1
export AWS_DEFAULT_REGION=us-east-1
```

## 2. Create the custom VPC

```bash
VPC_ID=$(aws ec2 create-vpc --cidr-block 10.0.0.0/16 --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=vpc,Tags=[{Key=Name,Value=cse363-portal-vpc}]' \
  --query 'Vpc.VpcId' --output text)
aws ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-support --region "$AWS_REGION"
aws ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-hostnames --region "$AWS_REGION"
```

## 3. Create the public subnet

```bash
PUBLIC_SUBNET_ID=$(aws ec2 create-subnet --vpc-id "$VPC_ID" \
  --cidr-block 10.0.1.0/24 --availability-zone us-east-1a --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=cse363-portal-public}]' \
  --query 'Subnet.SubnetId' --output text)
aws ec2 modify-subnet-attribute --subnet-id "$PUBLIC_SUBNET_ID" \
  --map-public-ip-on-launch --region "$AWS_REGION"
```

## 4. Create the private subnet

```bash
PRIVATE_SUBNET_ID=$(aws ec2 create-subnet --vpc-id "$VPC_ID" \
  --cidr-block 10.0.2.0/24 --availability-zone us-east-1a --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=cse363-portal-private}]' \
  --query 'Subnet.SubnetId' --output text)
```

The private subnet is intentionally empty. Do not place PostgreSQL in it for this MVP.

## 5. Create and attach the Internet Gateway

```bash
IGW_ID=$(aws ec2 create-internet-gateway --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=internet-gateway,Tags=[{Key=Name,Value=cse363-portal-igw}]' \
  --query 'InternetGateway.InternetGatewayId' --output text)
aws ec2 attach-internet-gateway --vpc-id "$VPC_ID" \
  --internet-gateway-id "$IGW_ID" --region "$AWS_REGION"
```

## 6. Create and associate the public route table

```bash
PUBLIC_RT_ID=$(aws ec2 create-route-table --vpc-id "$VPC_ID" --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=route-table,Tags=[{Key=Name,Value=cse363-portal-public-rt}]' \
  --query 'RouteTable.RouteTableId' --output text)
aws ec2 create-route --route-table-id "$PUBLIC_RT_ID" \
  --destination-cidr-block 0.0.0.0/0 --gateway-id "$IGW_ID" --region "$AWS_REGION"
aws ec2 associate-route-table --route-table-id "$PUBLIC_RT_ID" \
  --subnet-id "$PUBLIC_SUBNET_ID" --region "$AWS_REGION"
```

## 7. Create and associate the private route table

```bash
PRIVATE_RT_ID=$(aws ec2 create-route-table --vpc-id "$VPC_ID" --region "$AWS_REGION" \
  --tag-specifications 'ResourceType=route-table,Tags=[{Key=Name,Value=cse363-portal-private-rt}]' \
  --query 'RouteTable.RouteTableId' --output text)
aws ec2 associate-route-table --route-table-id "$PRIVATE_RT_ID" \
  --subnet-id "$PRIVATE_SUBNET_ID" --region "$AWS_REGION"
```

The private table has the VPC-local route only. Do not add an Internet Gateway route or a NAT route.

## 8. Understand the automatically created main route table

AWS creates a main route table with every VPC. It has the VPC-local route only and no name tag. It is the third route-table record in the account. It is not associated with either designed subnet, because both subnets have explicit associations. Do not add a default route to the main table: that would give the private subnet an Internet path if its explicit association were ever removed.

## 9. Create the security group

```bash
SG_ID=$(aws ec2 create-security-group --group-name portal-web \
  --description "CSE363 portal web security group" --vpc-id "$VPC_ID" \
  --region "$AWS_REGION" --query 'GroupId' --output text)
aws ec2 authorize-security-group-ingress --group-id "$SG_ID" \
  --protocol tcp --port 80 --cidr 0.0.0.0/0 --region "$AWS_REGION"
```

Do not add TCP 22. Do not add TCP 5432. Keep the default outbound rule so the instance can pull images, reach SSM and call S3.

## 10. Launch one EC2 instance

Use Amazon Linux 2023 and `t3.medium`. Resolve the AMI through SSM Parameter Store, or supply an approved AMI ID:

```bash
AMI_ID=$(aws ssm get-parameters \
  --names /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --region "$AWS_REGION" --query 'Parameters[0].Value' --output text)

INSTANCE_ID=$(aws ec2 run-instances --image-id "$AMI_ID" --instance-type t3.medium \
  --subnet-id "$PUBLIC_SUBNET_ID" --security-group-ids "$SG_ID" \
  --iam-instance-profile Name=LabInstanceProfile \
  --metadata-options 'HttpTokens=required,HttpPutResponseHopLimit=2,HttpEndpoint=enabled' \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=8,VolumeType=gp3,Encrypted=true}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=cse363-portal}]' \
  --region "$AWS_REGION" --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids "$INSTANCE_ID" --region "$AWS_REGION"
```

## 11. Attach the pre-provisioned instance profile

The `--iam-instance-profile Name=LabInstanceProfile` argument above attaches the pre-provisioned profile. Do not create a new IAM user, role or policy. The profile contains `LabRole`; the application obtains temporary credentials through IMDSv2.

## 12. Create and attach the separate 10 GiB gp3 EBS data volume

```bash
DATA_VOL_ID=$(aws ec2 create-volume --availability-zone us-east-1a --size 10 \
  --volume-type gp3 --encrypted \
  --tag-specifications 'ResourceType=volume,Tags=[{Key=Name,Value=cse363-portal-data},{Key=Purpose,Value=cloud-portal-db}]' \
  --region "$AWS_REGION" --query 'VolumeId' --output text)
aws ec2 wait volume-available --volume-ids "$DATA_VOL_ID" --region "$AWS_REGION"
aws ec2 attach-volume --volume-id "$DATA_VOL_ID" \
  --instance-id "$INSTANCE_ID" --device /dev/sdf --region "$AWS_REGION"
```

## 13. Configure the EBS mount and safety guard

On the instance, identify the real device with `lsblk`. Nitro instances usually expose `/dev/sdf` as `/dev/nvme1n1` or `/dev/nvme2n1`.

```bash
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINT
sudo EBS_DEVICE=/dev/nvme1n1 bash scripts/mount_ebs.sh
```

`scripts/mount_ebs.sh` refuses to format a device that already has a foreign filesystem, writes an `/etc/fstab` entry by UUID with `nofail`, and sets `pgdata` ownership to `70:70` with mode `700`. Because `nofail` lets boot succeed without the volume, always run the guard before starting PostgreSQL:

```bash
ENV_FILE=.env bash scripts/check_ebs_mount.sh
```

Set `PGDATA_HOST_BIND=/mnt/ebs-pgdata/pgdata` in `.env` on EC2.

## 14. Configure the private S3 bucket

Create a globally unique bucket, enable versioning, enable AES256 default encryption, and block all public access:

```bash
BUCKET="<S3_BUCKET_NAME>"
aws s3api create-bucket --bucket "$BUCKET" --region "$AWS_REGION"
aws s3api put-bucket-versioning --bucket "$BUCKET" \
  --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket "$BUCKET" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

Do not make objects public. The application uses 300-second presigned GET URLs.

## 15. Connect to EC2 through Systems Manager

Use Session Manager, not SSH:

```bash
aws ssm start-session --target "$INSTANCE_ID" --region "$AWS_REGION"
```

The instance profile must include the SSM managed policy (the Learner Lab `LabRole` includes `AmazonSSMManagedInstanceCore`). TCP 22 stays closed at the security group.

## 16. Install Docker and Docker Compose

On Amazon Linux 2023:

```bash
sudo dnf update -y
sudo dnf install -y docker docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"   # re-login for interactive use
docker --version
docker compose version
```

Docker Compose must be v2.24 or later for the `!override` tag in `compose.ec2.yaml`.

## 17. Prepare the environment file securely

```bash
cd /opt/cloud-portal
cp .env.example .env
chmod 600 .env
# Edit .env with a text editor:
# SECRET_KEY=<long random string>
# POSTGRES_PASSWORD=<local secret>
# STORAGE_BACKEND=s3
# S3_BUCKET=<S3_BUCKET_NAME>
# S3_REGION=us-east-1
# PGDATA_HOST_BIND=/mnt/ebs-pgdata/pgdata
```

Never commit `.env`. Never paste its contents into a report, screenshot or chat.

## 18. Build and start the Compose stack

```bash
ENV_FILE=.env bash scripts/check_ebs_mount.sh
docker compose -f compose.yaml -f compose.ec2.yaml config --quiet
docker compose -f compose.yaml -f compose.ec2.yaml up -d --build
```

The guard must pass before the database starts. If it fails, fix the mount; do not start the stack on the root disk.

## 19. Run database migrations

```bash
docker compose -f compose.yaml -f compose.ec2.yaml exec -T web flask db upgrade
docker compose -f compose.yaml -f compose.ec2.yaml exec -T web flask db current
```

The expected head is `9c4d1e7a3b2f`. Seed synthetic data only if the deployment is a fresh demo:

```bash
docker compose -f compose.yaml -f compose.ec2.yaml exec -T web flask portal seed
```

## 20. Verify container health and the HTTP response

```bash
docker compose -f compose.yaml -f compose.ec2.yaml ps
curl -fsS http://127.0.0.1/healthz
PUBLIC_IP=$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
  --region "$AWS_REGION" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
curl -sSI "http://$PUBLIC_IP/healthz" | head -n 1
```

Expected: both containers `Up (healthy)`, `/healthz` returns `{"status":"ok"}`, and the public HTTP response is `200`.

## 21. Run the read-only AWS checks

```bash
INSTANCE_ID="$INSTANCE_ID" S3_BUCKET="$BUCKET" bash scripts/aws_checks.sh
```

The script runs read-only `sts:GetCallerIdentity`, EC2 describe calls, EBS describe calls, and S3 listing/versioning/public-access-block reads. It creates, modifies and deletes nothing. Record the caller identity shown by `sts:GetCallerIdentity` in your own output; do not assume it is the EC2 instance role.

## 22. Verify the application workflow

1. Open `http://<PUBLIC_IP>/` and log in as a synthetic student.
2. Create a booking with a future UTC window and attach a small allowed file.
3. Log in as an administrator and approve the booking.
4. Create a second overlapping request and confirm that approval is refused.
5. Download the attachment and confirm the presigned URL works before it expires.
6. Confirm that a start time earlier than the current UTC time is rejected with a clear message.

Record the result. Do not use real student data.

---

## Cost and cleanup notes

- The EC2 instance, public IPv4, EBS volumes, snapshots and S3 storage can incur charges.
- Stop the instance between sessions to stop compute charges. EBS and snapshots continue to charge while they exist.
- Do not delete the EBS data volume, snapshots or S3 objects until the grade is published and the owner approves.
- Never delete `LabRole` or `LabInstanceProfile`.
- `scripts/cleanup_checklist.sh` is read-only. It lists resources and prints manual steps; it deletes nothing.

## What this guide does not claim

- It does not claim that the commands were run while this public release was prepared.
- It does not claim that Terraform originally created every existing resource. The saved Terraform plan is a refresh of existing resources.
- It does not claim that the full `LabRole` permission set was inspected. R3 is met through the brief alternative (pre-provisioned `LabRole`, keyless IMDSv2, denied `iam:CreateUser`); limitation: `LabRole` is broader than least privilege. See [`IAM_PERMISSION_MATRIX.md`](IAM_PERMISSION_MATRIX.md).
