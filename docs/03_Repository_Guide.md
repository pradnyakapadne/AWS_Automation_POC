# Repository guide

This guide describes the current simplified source tree. Generated caches,
local state, private variables, and plans are intentionally absent from Git.

```text
.
|-- .github/
|   `-- workflows/
|       |-- application.yml
|       `-- infrastructure.yml
|-- config.yml
|-- guides/
|   |-- README.md
|   |-- 01_Governance_and_Scope.md
|   |-- 02_Architecture_Guide.md
|   |-- 03_Repository_Guide.md
|   |-- 04_Quick_Start_Guide.md
|   |-- 05_Workflows_and_CI-CD.md
|   |-- 06_Operations_Guide.md
|   |-- 07_Glossary.md
|   |-- 08_Consolidated_Testing_Report.md
|   |-- 09_POC_Status_and_Completion_Report.md
|   `-- Cloud_Custodian_POC_Architecture.drawio
|-- evidence/
|   `-- local-validation.md
|-- infra/
|   |-- main.tf
|   |-- permissions.tf
|   |-- variables.tf
|   |-- outputs.tf
|   |-- versions.tf
|   |-- .terraform.lock.hcl
|   `-- cicd/
|       |-- main.tf
|       |-- terraform_roles.tf
|       |-- variables.tf
|       |-- outputs.tf
|       |-- versions.tf
|       |-- terraform.tfvars.example
|       `-- .terraform.lock.hcl
|-- src/
|   |-- handler.py
|   |-- ownership.py
|   `-- report.py
|-- .dockerignore
|-- .gitignore
|-- AGENTS.md
|-- Dockerfile
|-- README.md
`-- requirements.lock
```

## Application

| Path | Purpose |
|---|---|
| `src/handler.py` | Validates configuration, constructs native Custodian managers, discovers resources, coordinates ownership resolution/tagging, and sends the report |
| `src/ownership.py` | Resource-specific creation-event mapping, CloudTrail matching, approved creator resolution, and re-read/tag/verify safety |
| `src/report.py` | Operational state interpretation and bounded plain-text report rendering |
| `config.yml` | Coverage selection, ownership tag key/write intent, and report sections |
| `requirements.lock` | Hash-pinned runtime dependency set |
| `Dockerfile` | Digest-pinned Lambda base image and immutable packaged source/configuration |

Policy definitions are assembled from the pinned Custodian registry at runtime;
there is no separate policy directory or policy-publication workflow.

## Infrastructure

| Path | Purpose |
|---|---|
| `infra/main.tf` | Runtime ECR, Lambda, IAM, CloudWatch, and EventBridge Scheduler resources |
| `infra/permissions.tf` | Scanner discovery/SES permissions and gated owner-tag permissions |
| `infra/variables.tf` | Private account/image/email/map inputs and disabled-by-default feature flags |
| `infra/outputs.tf` | Runtime identifiers and enabled-state outputs |
| `infra/versions.tf` | Terraform/provider versions and Mumbai provider boundary |
| `infra/cicd/main.tf` | Protected state bucket and OIDC bootstrap roles |
| `infra/cicd/terraform_roles.tf` | Narrow plan/apply role policies for runtime state and resources |
| `infra/cicd/terraform.tfvars.example` | Synthetic variable example only |
| `infra/**/.terraform.lock.hcl` | Provider selections; keep under version control |

The runtime root uses versioned S3 state and S3 lockfiles in hosted workflows.
The bootstrap root uses local Terraform state. That local state is ignored and
must be backed up securely, never committed. The current local bootstrap state
was reconstructed from AWS and had a no-change verification plan.

## Workflows

- `application.yml` owns offline application validation, image publication,
  and digest-based Lambda deployment/rollback.
- `infrastructure.yml` owns Terraform formatting/validation, saved-plan
  creation, and separately approved runtime apply.
- GitHub environments and OIDC roles separate image publishing, plan review,
  and apply.

## Deliberately absent

The simplified repository has no application reporter Lambda, Step Functions
workflow, application evidence bucket, DynamoDB lock/delivery table, pricing
catalog, policy release workflow, standalone build/validation scripts, or
dedicated `tests/` suite. These are not missing runtime dependencies.

`evidence/local-validation.md` is a historical summary. Some of its links
refer to generated `build/` artifacts that are no longer present locally.
