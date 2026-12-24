# Operations guide

## Current operating state

Last verified on 2026-12-24:

- `custodian-poc-scanner` was Active.
- The existing schedule targeted that Lambda but was Disabled.
- `ENABLE_OWNER_TAG_WRITE` was false.
- SES had a verified sending identity but the account was still in the SES
  sandbox.
- The ECR scanner repository and the versioned Terraform state bucket were
  present.
- The old reporter Lambda, Step Functions workflow, application DynamoDB
  table, application evidence bucket, and legacy publisher/provisioner roles
  were absent.

The scanner is deployed but daily scheduled operation and owner-tag writes are
not enabled. Do not infer production operation from Lambda state alone.

## Routine read-only checks

Using an authorized AWS profile, these commands inspect configuration only:

```powershell
aws lambda get-function-configuration --region ap-south-1 --function-name custodian-poc-scanner --query "{State:State,LastUpdateStatus:LastUpdateStatus,Timeout:Timeout,PackageType:PackageType}" --output table
aws scheduler get-schedule --region ap-south-1 --group-name custodian-poc --name custodian-poc-eod --query "{State:State,Target:Target.Arn}" --output table
aws ecr describe-repositories --region ap-south-1 --repository-names custodian-poc/scanner --query "repositories[0].repositoryUri" --output text
```

Treat account/region identity as a precondition. Do not print Lambda
environment values: they contain private email and identity-map data.

## Owner-tag readiness

Automatic tagging is only possible when all of the following are true:

- The selected configuration has `compliance.auto_tag: true`.
- Terraform has `enable_owner_tag_write: true` and the guarded write policy is
  present.
- The resource has a reviewed native tagging operation.
- Ownership is missing/empty and not an IaC conflict.
- One exact, successful, same-account creation event is found and maps to an
  approved IAM user.
- A pre-write re-read confirms the resource identity, scope, and tag state.
- The post-write read confirms the exact value.

Any nonempty value is preserved. A failed, ambiguous, or inconclusive check is
reported unresolved; it is never treated as permission to overwrite.

To enable writes, first review and approve the exact private-config and
Terraform changes. Then obtain a separate approval for a write-enabled smoke
test using known safe resources. This guide does not authorize either action.

## Schedule readiness

The existing EventBridge Scheduler rule is configured for 17:30
`Asia/Kolkata`, including weekends, and targets the scanner directly. It is
currently disabled. Activate it only after a separately approved plan and
successful review of reporting, coverage, runtime headroom, and operational
ownership. Do not create a second schedule.

## Reporting and monitoring

One plain-text email summarizes scan coverage, resource counts, ownership
outcomes, unresolved reasons, and operational status. The email can be partial
when any type is failed, partial, unsupported, or unscanned. Long detail
sections are truncated with a notice; summary counts include all processed
rows.

CloudWatch Logs is the execution log. The application does not retain reports
in an application bucket or delivery ledger. An uncertain SES response can
lead to duplicate email on retry. SES sandbox restrictions remain in effect.

## Rollback and recovery

- Application rollback means deploying a previously approved digest that
  remains in ECR. No Terraform apply is required for an image-only rollback.
- Infrastructure recovery requires a new reviewed plan against the versioned
  S3 runtime state. Do not use the old common/engine configuration against the
  migrated runtime resources.
- The `infra/cicd` root has a local state file reconstructed from current AWS
  resources. Back it up securely before operator changes; never commit it.
- The previous local private configs, plans, and generated validation artifacts
  were removed. Runtime private configuration and remote state objects remain
  in the protected S3 bucket.
