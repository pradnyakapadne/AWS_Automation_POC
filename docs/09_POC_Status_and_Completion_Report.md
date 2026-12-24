# POC status and completion report

**As of:** 2026-12-24

## Delivered

- Replaced the two-Lambda/reporting workflow with one container-image scanner
  Lambda and one direct Scheduler target.
- Packaged configuration and native Custodian policy construction in the
  immutable application image.
- Consolidated deployment automation into application and infrastructure
  GitHub Actions workflows using OIDC.
- Migrated retained resources to `state/runtime.tfstate`.
- Removed the legacy reporter, Step Functions workflow, application
  DynamoDB table, application policy/evidence bucket, obsolete runtime roles,
  and stale policy-publisher role.
- Reconstructed the local `infra/cicd` Terraform state by importing its
  configured live resources; the verification plan reported no changes.
- Preserved the existing ECR repository, scanner Lambda, direct scheduler
  target, SES identity, GitHub OIDC provider, and versioned Terraform state
  bucket.

## Current deployment state

- Scanner Lambda: Active.
- Schedule: Disabled; target remains the scanner Lambda.
- Owner-tag writes: Disabled by the infrastructure gate.
- ECR repository: Retained for immutable releases and digest-based rollback.
- SES: Sender identity verified; account remains in sandbox.
- Runtime Terraform state: Present in the versioned S3 bucket.
- `infra/cicd` local state: Reconstructed from 13 managed resources; one
  additional OIDC data-source address is in state. It is ignored by Git.
- Historical local plans, private variable files, state backups, generated
  reports, and build artifacts: Removed from this checkout.

The status checks do not constitute a new end-to-end scan, tag-write test, or
scheduled delivery test. The report artifacts from previous tests are not in
the current checkout.

## Remaining operational gates

1. Verify GitHub `main` branch protection and environment reviewers; the
   branch-protection setting was previously deferred and has not been
   re-verified here.
2. Keep `AWS_RELEASE_ENABLED` closed until those protections are confirmed.
3. Obtain separate approval for an owner-write policy/configuration update and
   a write-enabled smoke run.
4. Obtain separate approval to enable the existing 17:30 IST schedule after
   read-only coverage, runtime headroom, and SES delivery are confirmed.
5. SES production access is not enabled; sending remains subject to sandbox
   rules.
6. If the original test logs or live reports are needed, retrieve them from
   the user's external backup. They are not recoverable from this checkout.

## Cost and scope

No new AWS services, schedules, or workload resources were created during the
cleanup closeout or this documentation update. The POC remains bounded to the
approved account and Mumbai regional scope. Any future AWS change requires a
separate reviewed scope, explicit approval, and five-day incremental cost
estimate.
