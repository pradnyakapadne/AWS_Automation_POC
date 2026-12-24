# Consolidated testing and validation report

**Status date:** 2026-12-24

**Scope:** current simplified source, current runtime status, and recovery of
the local CI/CD bootstrap state.

## Current checks and outcomes

| Area | Result |
|---|---|
| Application validation design | Application CI runs hash-pinned dependency audit, Docker build, and `src.handler.validate()` with no network access inside the validation container |
| Terraform CI design | Infrastructure CI runs recursive formatting check, initializes both roots with backend disabled, and validates both |
| Bootstrap-state recovery | Imported 13 configured live resources into local `infra/cicd` state; state list contains 14 addresses including the GitHub OIDC data source |
| Bootstrap convergence | A read-only Terraform plan after import reported no changes |
| Retained scanner | Read-only AWS check reported Lambda `Active` and `LastUpdateStatus=Successful` |
| Safety gates | Read-only AWS check reported scheduler `DISABLED` and `ENABLE_OWNER_TAG_WRITE=false` |
| Legacy resource cleanup | Read-only checks reported no legacy reporter Lambda, Step Functions state machine, application DynamoDB table, application bucket, or deleted runtime/publisher/provisioner role |
| Retained services | ECR scanner repository, scanner log group, GitHub OIDC provider, SES identity, and versioned Terraform state bucket were present |
| SES mode | The sender identity was verified; SES production access was false, so sandbox limits still apply |

The state import and no-change plan read AWS and wrote only the local ignored
Terraform state. They did not apply infrastructure changes. The legacy
`custodian-poc-ci-policy-publisher` role was separately deleted after explicit
approval and verified absent.

## Current CI validation

Application workflow:

1. Installs the pinned `pip-audit` version.
2. Audits `requirements.lock` with hashes required.
3. Builds the Lambda image for Linux/amd64.
4. Calls `validate()` in a network-isolated container to load resource
   managers and validate the native Custodian policies.

Infrastructure workflow:

1. Runs `terraform fmt -check -recursive infra`.
2. Runs backend-disabled initialization and `terraform validate` for `infra/`
   and `infra/cicd/`.
3. Does not perform an AWS deployment during pull-request or push validation.

There is intentionally no dedicated pytest suite or Terraform fixture stack
in the simplified repository.

## Live-test boundary

No live scanner invocation, tag write, or schedule activation was performed as
part of this documentation update. A previous simplified-image smoke test was
reported successful, but its generated `build/` reports were removed from this
checkout. Do not treat the status checks above as a fresh end-to-end scan or
email-delivery test.

## Evidence limitations

The earlier documentation and `evidence/local-validation.md` reference
generated files under `build/preflight/`, `build/live-test/`, and `build/preview/`.
Those local artifacts were removed during cleanup, and the application
evidence bucket was also deleted after its versions and markers were manually
removed. The remaining Git record is a summary, not a replacement for those
logs, plans, or live reports. Consult the user's external backup if exact
historical artifacts are required.

## Reproducible offline commands

Use the commands in [Quick start](04_Quick_Start_Guide.md). These validate
the current source and provider schemas without applying AWS changes.
