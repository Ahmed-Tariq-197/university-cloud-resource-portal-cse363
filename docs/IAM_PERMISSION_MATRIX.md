# IAM Permission Matrix and Proposed S3 Policy

**Course:** CSE363 Cloud Computing · **Institution:** Alamein International University

This public document uses placeholders: `<AWS_ACCOUNT_ID>`, `<S3_BUCKET_NAME>`, `<EC2_INSTANCE_ID>`. Account-specific values and evidence transcripts are retained separately in the private academic submission archive.

## 1. R3 status

R3 is **met through the alternative written in the brief**: the pre-provisioned `LabInstanceProfile`/`LabRole` is attached, credentials are keyless through IMDSv2, and `iam:CreateUser` is denied.

**Limitation:** `LabRole` has seven attached policies (three lab customer-managed policies plus SSM, EKS cluster, ECR read-only and EKS worker-node policies) and no inline policies, so it is broader than least privilege. The JSON of the three customer-managed policies cannot be read because of an explicit deny.

## 2. IAM permission matrix

| Layer / principal | Action | Resource | Observed result |
|---|---|---|---|
| Team / operator CLI | `sts:GetCallerIdentity`, `ec2:Describe*`, `s3:ListBucket`, `s3:GetBucket*`, `ec2:DescribeVolumes/Snapshots` | account / bucket | Allowed in read-only checks |
| Team / operator CLI | `iam:GetInstanceProfile`, `GetRole`, `ListRolePolicies`, `ListAttachedRolePolicies` | `LabInstanceProfile`, `LabRole` | Allowed |
| Team / operator CLI | `iam:GetPolicy`, `iam:ListPolicyVersions` on the three lab customer-managed policies | customer-managed policies | **Denied** — explicit deny in the operator policy |
| EC2 workload (`LabInstanceProfile` → `LabRole`, IMDSv2) | `iam:ListUsers`, `iam:ListRoles`, `iam:ListAttachedRolePolicies` | IAM read | **Allowed** |
| EC2 workload | `s3:ListBucket` (`aws s3 ls`), `ec2:DescribeInstances` | bucket / account | **Allowed** |
| EC2 workload | `organizations:DescribeOrganization` | organization | **Denied** — `AccessDeniedException` |
| EC2 workload | `iam:CreateUser` | IAM users | **Denied** — no identity-based policy allows the action |
| EC2 workload | `iam:GetPolicy`, `iam:ListPolicyVersions` on the lab customer-managed policies | customer-managed policies | **Denied** — explicit deny in the instance-role policy |
| EC2 workload | `s3:PutObject`, `s3:GetObject` | `attachments/*` | Live upload/download succeeded; those transcripts do not print the caller ARN, so not marked `Allowed` on principal evidence alone |
| EC2 workload | `s3:DeleteObject` | `attachments/*` | Required by `S3Storage.delete()`; unit-tested with mocked `boto3` only |
| S3 access (application) | `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` | `arn:aws:s3:::<S3_BUCKET_NAME>/attachments/*` | Required actions checked against `app/services/s3_service.py`; no `s3:ListBucket` needed by the application |
| S3 access (operator setup) | `s3:PutBucketVersioning`, `PutBucketEncryption`, `PutPublicAccessBlock` | bucket | Performed once by the operator; bucket configuration verified |

The instance can read IAM list metadata. The operator account and the EC2 role are separate identities; a policy-document denial for one does not prove the permissions of the other.

## 3. Proposed least-privilege S3 policy — PROPOSED, NOT APPLIED

**Status: proposed, not applied.** The Learner Lab denies IAM policy creation; this policy was not attached to any role or applied to the bucket.

Actions checked against `app/services/s3_service.py`:

- `S3Storage.store()` calls `put_object(..., ServerSideEncryption="AES256")` → `s3:PutObject`.
- `S3Storage.retrieve_stream()` calls `get_object()` → `s3:GetObject`.
- `S3Storage.download_url()` calls `generate_presigned_url("get_object", ...)` → `s3:GetObject`.
- `S3Storage.delete()` calls `delete_object()` → `s3:DeleteObject` (best-effort cleanup after a failed database commit).
- The application does not list the bucket, so `s3:ListBucket` is not included.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ProposedAttachmentObjectAccess",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:GetObject",
        "s3:DeleteObject"
      ],
      "Resource": "arn:aws:s3:::<S3_BUCKET_NAME>/attachments/*"
    }
  ]
}
```
