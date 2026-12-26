# Cloud Custodian standalone ownership POC

This repository contains a single-account AWS ownership scanner built with
Cloud Custodian, Terraform, GitHub Actions, and one container-image Lambda.
The scanner reads selected services across configured regions, checks the
owner tag, and sends a consolidated HTML and plain-text SES report. The first
client release is read-only. The existing Mumbai POC retains its approved
account, service scope and region until separately authorized.

## Client configuration

The tracked `config.yaml` is a synthetic example. Keep one populated copy in
the protected GitHub secret `CLIENT_CONFIG_YAML`. For private local review,
use ignored `config.private.yaml`. Never commit a populated configuration.
Protect the private ECR image, environment secrets, Terraform plans and state.
The bootstrap account guard is independent of the YAML account ID.

- `aws` selects one standalone account, the deployment and SES home region,
  regional targets and the global inventory switch. Additional client regions
  require scope approval. Global checks run once, including CloudFront WAF
  through us-east-1. A home-region change needs an isolated backend and bootstrap review.
- `services` selects parent groups from `policies.yml`. Each group lists
  native Custodian managers and read actions. The scanner and Terraform use the
  same selection. Review IAM changes and validate all variants when updating
  the pinned package. KMS is excluded. CloudWatch Events uses EventBridge.
- `ownership` defines the exact tag key and permitted email suffixes. Keep
  `auto_tag: false`. The runtime rejects enabling writes without a separate
  management-evidence design and reviewed permissions.
- `schedule` defaults to disabled with a daily 17:30 Asia/Kolkata expression.
  `report` sets the verified SES sender, recipients and optional operational summary.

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
may download the pinned provider. Historical workflow examples appear in
[docs/04_Quick_Start_Guide.md](docs/04_Quick_Start_Guide.md) and
[docs/05_Workflows_and_CI-CD.md](docs/05_Workflows_and_CI-CD.md).

## Reading the email

Inventory failures, runtime limits and inaccessible tags produce partial coverage.
Unverified owners require review. An existing nonempty owner tag is preserved.
For missing tags the scanner first checks stack and management markers. It
then matches successful creation events by service, resource, account and region
where a reviewed lookup exists. CloudTrail event history is bounded to 90 days,
12 pages per event name and region, and the remaining Lambda runtime.
The Lambda reserves time to send one SES message; report size limits can omit rows.

The creation method is a hint. IaC resources belong in the deployment code.
An exact Identity Center role, matching assumed-role session, approved email
domain and likely console evidence can suggest a creator. Terraform can use
the same session and later import manually created resources. Ambiguous cases
stay unresolved. Some inventory types have no tag API or reliable creation
identifier and require manual review. Resource state alone cannot prove use.

### Coverage at the pinned version

The current catalog includes 106 unique native types across 19 parent groups.
Terraform uses the listed read operations for each selected group. Each
variant is inventory-only. When tag data is inaccessible or unsupported,
the report requests verification. The creation-event specifications in
`src/ownership.py` cover 32 variants. A reviewed lookup can still yield
no usable event. For the remaining variants the scanner checks available
IaC markers and leaves missing attribution unresolved.

## Release preparation

The workflows require the independent `AWS_ACCOUNT_ID` guard and private
`CLIENT_CONFIG_YAML`. Terraform uses `BOOTSTRAP_IMAGE_URI` for the approved
existing digest in that account's home-region scanner repository. Bootstrap
inputs stay separate from scan settings. The old runtime variable object
is no longer consumed. Protect the GitHub environments and review the
OIDC repository subject before onboarding a client.

The image contains the reviewed YAML, catalog and HTML template. Inventory
configuration changes require a matching image and Terraform review. Lambda
checks the account, region and configuration revision before scanning.
Pause the schedule for a settings cutover; an unmatched image fails closed.
Review any removal of legacy tag permissions separately. Publish the approved
digest, review and apply the exact saved infrastructure plan, then deploy
the matching digest. Rollback needs a digest matching the approved settings
or a coordinated settings rollback. Verify a separately approved manual
read-only report before activating scheduling. Each AWS operation requires
its own scope, five-day estimate and approval.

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

## Historical POC documentation

- [Documentation index](docs/README.md)
- [Governance and scope](docs/01_Governance_and_Scope.md)
- [Architecture](docs/02_Architecture_Guide.md) and
  [draw.io diagram](docs/Cloud_Custodian_POC_Architecture.drawio)
- [Repository guide](docs/03_Repository_Guide.md)
- [Quick start](docs/04_Quick_Start_Guide.md)
- [Workflows and CI/CD](docs/05_Workflows_and_CI-CD.md)
- [Operations](docs/06_Operations_Guide.md)
- [Glossary](docs/07_Glossary.md)
- [Consolidated testing report](docs/08_Consolidated_Testing_Report.md)
- [POC status and completion report](docs/09_POC_Status_and_Completion_Report.md)
