# Governance and scope

## Purpose

The POC identifies supported AWS resources whose ownership is missing or
unresolved, reports selected operational status, and can optionally add a
verified creator's approved email as an owner tag. It is a monitoring and
ownership-compliance POC, not a multi-account governance platform.

## Fixed boundaries

- Use only the approved existing standalone AWS account.
- Regional discovery and writes are restricted to Mumbai (`ap-south-1`).
- Eligible global resources may use global-service endpoints only when the
  resource itself is global.
- Do not add AWS Organizations, organizational units, member accounts, SCPs,
  cross-account discovery, or multi-account execution.
- Do not create another schedule or replace existing retained AWS resources.
- Preserve the current account plan and credit eligibility.

Supported service families are EC2, EBS, Elastic IP, EKS, ECS, S3, RDS,
DynamoDB, and ELB. Exact Custodian resource names and report-only limitations
are in the [architecture guide](02_Architecture_Guide.md).

## Approval model

Each AWS-changing operation is separate. Before it runs, the operator must
review and approve the exact operation, affected resources and permissions,
five-day incremental cost estimate, and operational effect. This applies to:

- Terraform infrastructure changes and CI/CD bootstrap changes.
- Image or policy publication.
- Manual live scans and smoke tests.
- Owner-tag permission changes or owner-tag writes.
- Schedule activation or timing changes.
- Resource deletion or cleanup.

An approval for one operation does not authorize a different AWS change.
Read-only status checks and offline validation do not activate these gates.

GitHub release jobs are constrained to this repository, `main`, and
`AWS_RELEASE_ENABLED=true`. OIDC role trust is further restricted to the
corresponding protected GitHub environment. The `poc-image-publish`,
`poc-terraform-plan`, and `poc-terraform-apply` environments must be reviewed
for required reviewers and deployment branch rules before release. Main branch
protection is a separate GitHub setting and must not be assumed from workflow
conditions alone.

## Ownership and tagging policy

1. The application reads the configured ownership key (default: `owner`).
2. Any nonempty value is preserved. Whitespace-only values are reported for
   review, not overwritten.
3. Only missing or empty values are candidates for creator resolution.
4. Creator resolution requires one exact successful same-account creation
   event in the expected region and an explicit map from the creating IAM user
   ARN to an approved email.
5. Shared-role sessions, service principals, missing/ambiguous events, and
   unmapped users remain unresolved.
6. A tag write requires both `config.yml`'s `auto_tag: true` and Terraform's
   `enable_owner_tag_write: true`. The current infrastructure setting is
   disabled.
7. Before writing, the code re-reads the resource and checks its identity,
   scope, tags, and IaC ownership markers. It then uses a native Custodian tag
   action and verifies the result.

Types without reviewed safe native tag operations or reliable creation
evidence are report-only. The application must not replace an existing
ownership value or infer a creator from a role session name.

## Identity, secrets, and state

- The runtime role is limited to discovery, logging, SES delivery, and the
  reviewed tag-only permissions represented in `infra/permissions.tf`.
- GitHub Actions use OIDC; do not create long-lived AWS access keys.
- Sender, recipients, and the creator identity map are supplied through
  private deployment configuration. Never print them in workflow logs or
  commit them.
- Terraform state, saved plans, and private variable files remain outside Git.
  Runtime state, private configuration, and private plans use the existing
  versioned S3 state bucket and S3 lockfiles.
- The application does not store reports in S3 or DynamoDB. Reports are
  delivered through SES; operational logs go to CloudWatch Logs.

## Current operational gates

As last verified on 2026-12-24, the scanner was Active, but the EventBridge
schedule and owner-tag write permission were disabled. SES was still in
sandbox. These settings are deliberate safety controls, not evidence that
daily production operation has been activated.
