# Cloud Custodian standalone ownership POC

This repository contains a single-account AWS ownership scanner built with
Cloud Custodian, Terraform, GitHub Actions, and one container-image Lambda.
The scanner discovers supported resources, reports ownership and operational
status, optionally tags eligible resources with a verified creator's approved
email, and sends one consolidated plain-text SES report.

## Boundaries

- Workload account: the existing approved standalone AWS account only.
- Regional services: Mumbai (`ap-south-1`) only.
- Global APIs: only for eligible global resources, not to expand regional scope.
- No AWS Organizations, multi-account governance, Step Functions, application
  report bucket, DynamoDB lock, pricing catalog, or dedicated local test suite.
- The schedule and owner-tag write permission are currently disabled.
- Never commit credentials, real identity maps, email lists, Terraform state,
  private variables, or saved Terraform plans.

The scanner's supported services and resource variants are listed in
[guides/02_Architecture_Guide.md](guides/02_Architecture_Guide.md). Unsupported
types and partial scans are reported; the scanner does not silently treat
unknown coverage as success.

## Quick start

Prerequisites for offline validation:

- Docker Desktop (Linux/amd64 image build support).
- Terraform 1.15.6.
- Python 3.12 is used by application CI.

From PowerShell, run:

```powershell
docker build --platform linux/amd64 --provenance=false -t cloud-custodian-poc:local .
docker run --rm --network none --entrypoint python cloud-custodian-poc:local -c "from src.handler import validate; print(len(validate()), 'resource policies validated')"
terraform fmt -check -recursive infra
terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra validate
terraform -chdir=infra/cicd init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/cicd validate
```

These checks do not deploy or invoke AWS resources. Terraform initialization
may download the pinned provider. For the full operator workflow, see
[guides/04_Quick_Start_Guide.md](guides/04_Quick_Start_Guide.md) and
[guides/05_Workflows_and_CI-CD.md](guides/05_Workflows_and_CI-CD.md).

## Runtime and safety controls

`config.yml` defines the resource coverage, ownership tag key, and report
sections. The infrastructure-controlled `enable_owner_tag_write` setting is a
second authorization gate for tagging. A write requires both gates, a verified
successful creation event, a matching approved IAM-user mapping, and a safe
native tag action. Existing nonempty ownership tags are preserved.

The Terraform runtime state and private runtime variables are held in the
versioned S3 state bucket. Application policy definitions and configuration
are packaged in the image; there is no policy-publication workflow or separate
report-storage service.

## GitHub Actions

There are two workflows:

- `application.yml`: offline CI, immutable image publication, digest-based
  deployment, and digest-based rollback.
- `infrastructure.yml`: Terraform validation, private plan creation, and
  separately approved application of the exact saved plan.

Release jobs require `main` and the repository variable
`AWS_RELEASE_ENABLED=true`; jobs target GitHub environments, whose required
reviewers and branch rules must be verified separately. Each run generates
its own release ID. No `approval_reference` input is used. Branch-protection
settings are managed in GitHub and must be verified separately.

## Current documentation

- [Documentation index](guides/README.md)
- [Governance and scope](guides/01_Governance_and_Scope.md)
- [Architecture](guides/02_Architecture_Guide.md) and
  [draw.io diagram](guides/Cloud_Custodian_POC_Architecture.drawio)
- [Repository guide](guides/03_Repository_Guide.md)
- [Quick start](guides/04_Quick_Start_Guide.md)
- [Workflows and CI/CD](guides/05_Workflows_and_CI-CD.md)
- [Operations](guides/06_Operations_Guide.md)
- [Glossary](guides/07_Glossary.md)
- [Consolidated testing report](guides/08_Consolidated_Testing_Report.md)
- [POC status and completion report](guides/09_POC_Status_and_Completion_Report.md)
