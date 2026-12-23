# Cloud Custodian standalone AWS POC

This repository implements the approved [final plan](docs/02_Cloud_Custodian_Implementation_Plan.md) and [architecture](docs/01_Cloud_Custodian_Architecture.drawio). Cloud Custodian inventories EC2, EBS and Elastic IP resources in Mumbai and supports a daily reporting schedule. A single consolidated report describes ownership, observed usage state, creation evidence and estimated next-24-hour cost.

## Scope and approvals

The POC runs in the existing standalone account in Mumbai. Organizational governance and multi-account functionality are prohibited. The account plan must remain as-is to preserve credit eligibility.

Every AWS deployment, policy/image publication, live test, owner write, schedule activation and cleanup requires its own approval and five-day cost estimate. Local commands below use synthetic data. The initial AWS infrastructure has the schedule and owner writes disabled. See [deployment approval sequence](docs/03_Deployment_Approval_Sequence.md).

## Documentation and final status

The Phase 1 POC implementation, approved live and preventive tests, IaC validation and fixture-only cleanup are complete. Common and engine infrastructure is retained with scheduling and automatic owner writes disabled. Use the [documentation index](docs/README.md) to select an audience-specific guide, the [exhaustive testing report](docs/11_Exhaustive_Testing_Report.md) for results, and the [completion report](docs/12_POC_Completion_Report.md) for the final state.

| Capability or task | Current status |
|---|---|
| Scanner, S3 policy releases, reporting and cost estimation | Completed and tested |
| Terraform deployment, IAM preventive tests and fixture cleanup | Completed and verified |
| End-to-end CI/CD pipeline | Local development complete; GitHub publication, hosted validation, protected environment setup, AWS bootstrap and approved end-to-end release verification remain pending |
| Daily scheduled execution | Disabled — configured at 17:30 IST; activation and first scheduled-run verification pending approval |
| Automatic owner tagging | Disabled after successful testing — future operational scope, mapping and enablement pending approval |

See the [CI/CD local implementation guide](docs/14_CICD_Local_Implementation_Guide.md) for the prepared workflows, setup and release procedure, and the [pending operational implementation plan](docs/13_Pending_Operational_Implementation_Plan.md) for the five-day estimates and approval gates. The completed live tests used five individually approved manual workflow invocations.

## Project structure

| Path | Purpose |
|---|---|
| `policies/` | Nine detection policies across EC2, EBS and Elastic IP |
| `src/scanner/` | Custodian inventory, CloudTrail correlation and scoped owner tagging |
| `src/shared/` | Account guards, immutable run and policy release management |
| `src/reporter/` | Pricing, HTML/JSON report, DynamoDB send guard and SES |
| `rates/mumbai.json` | Reviewed AWS public Mumbai rate catalog |
| `infra/common/` | S3, ECR, DynamoDB, SES identities, reporter, IAM |
| `infra/engine/` | Scanner, Step Functions, Scheduler, alarm and roles |
| `infra/fixtures/` | Independently planned minimal targeted test fixtures, separate approval and state |
| `infra/cicd/` | Locally prepared private remote-state bucket, GitHub OIDC and tightly scoped release roles |
| `.github/workflows/` | Automatic source validation and separately approved image, policy, plan and Lambda release workflows |
| `scripts/` | Local build, validation, policy publication and preview |
| `tests/` | Synthetic unit and stubbed AWS API integration tests |
| `examples/` | Offline pricing and configuration examples |

## Local setup and validation

Prerequisites already selected for this POC are Python 3.12, Terraform 1.15.6, Docker Linux containers and AWS CLI v2 (only for later AWS work). The AWS provider is locked to 6.75.0. The runtime package is c7n 0.9.53. Runtime and local development dependencies have hash-locked files. The Linux/AMD64 Lambda base image is pinned by digest in `base-image.lock`.

PowerShell, from the repository root:

```powershell
uv venv --python 3.12 .venv
uv pip sync --python .venv\Scripts\python.exe --require-hashes requirements-dev.lock
$env:AWS_EC2_METADATA_DISABLED = "true"
.venv\Scripts\python.exe -m scripts.publish_policies validate
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m scripts.build_reporter
.venv\Scripts\python.exe -m scripts.preview
terraform fmt -check -recursive infra
terraform -chdir=infra/common init -backend=false
terraform -chdir=infra/common validate
terraform -chdir=infra/common test
terraform -chdir=infra/engine init -backend=false
terraform -chdir=infra/engine validate
terraform -chdir=infra/engine test
terraform -chdir=infra/fixtures init -backend=false
terraform -chdir=infra/fixtures validate
terraform -chdir=infra/fixtures test
terraform -chdir=infra/cicd init -backend=false
terraform -chdir=infra/cicd validate
terraform -chdir=infra/cicd test
.\scripts\build_scanner.ps1
```

The Terraform tests use `mock_provider "aws"` and synthetic account IDs. The Custodian integration tests use botocore Stubber with dummy credentials and no network calls. The test-safe script `scripts/validate_local.ps1` runs these checks (using the Python standard-library test runner). Linux equivalents are in `scripts/validate_local.sh` and `scripts/build_scanner.sh`. Public dependency/provider/base-image downloads do not use the AWS account.

Generated artifacts:

- `build/reporter.zip` contains the reporter, regional pricing catalog and pinned pure-Python SDK dependencies.
- `cloud-custodian-poc:local` is the local Linux container. Operational YAML remains in `policies/`.
- `build/preview/report.html`, `report.json` and `report.txt` contain synthetic offline reporting examples.

Run dependency audit when network access for the public advisory database is authorized:

```powershell
.venv\Scripts\pip-audit.exe -r requirements.lock --require-hashes --disable-pip --format json --output build/dependency-audit.json
```

## Configuration and deployment order

1. Confirm the actual standalone AWS account ID, region, account plan, credits, service availability and authorized operator principal. Use the approved temporary AWS CLI profile; never copy credentials into this repository. SES addresses may be confirmed separately.
2. Copy each `terraform.tfvars.example` to the respective private `terraform.tfvars`. Substitute actual approved values. There is independent local Terraform state in `infra/common` and `infra/engine`. State includes private values, so keep it private and back it up securely. For a reviewed pre-existing remote state backend use the sample backend configuration, without using the POC evidence bucket.
3. Prepare the common Terraform plan after account configuration. Inspect the saved plan and get approval before applying it.

```powershell
# AWS read-only plan preparation requires the confirmed account/profile.
$env:AWS_PROFILE = "<approved-profile>"
aws sts get-caller-identity --profile $env:AWS_PROFILE
terraform -chdir=infra/common plan -out=common.tfplan
terraform -chdir=infra/common show common.tfplan
# Execute only once that exact plan receives explicit approval.
terraform -chdir=infra/common apply common.tfplan
terraform -chdir=infra/common output
```

SES sandbox delivery requires verified sender and every recipient in Mumbai. The initial common stack can be reviewed and deployed with `enable_email_delivery=false`, an empty sender, empty recipients and no new identities. The reporter can produce S3 evidence but has no SES send permission or email-delivery lock permission. Once the user confirms addresses, present a separate approved plan to configure sender/recipients, create only approved verification identities if needed, and subsequently enable delivery after verification. Creating an identity sends a verification message. Reuse existing verified identities where possible.

4. After separate approval for image publication, authenticate Docker using the approved profile in Mumbai, tag the reviewed local image to the output ECR repository with a unique immutable release tag, push it, and read the pushed ECR digest. Record the repository URI with `@sha256:<digest>`. The common stack grants Lambda image access. Keep the deployed image tagged to prevent the untagged-image lifecycle rule expiring it.

```powershell
# Individually approved image publication only.
$repo = terraform -chdir=infra/common output -raw ecr_repository_url
$registry = $repo.Split('/')[0]
aws ecr get-login-password --region ap-south-1 --profile $env:AWS_PROFILE | docker login --username AWS --password-stdin $registry
docker tag cloud-custodian-poc:local "${repo}:<unique-release-tag>"
docker push "${repo}:<unique-release-tag>"
aws ecr describe-images --region ap-south-1 --repository-name "<poc-id>/scanner" --image-ids imageTag="<unique-release-tag>"
```

5. After separate approval, publish initial policies from the local repository using the scoped publisher role/session. The script validates YAML, writes files to a unique release prefix, checks exact object versions and checksums, then uploads the active manifest last. If Git is initialized, pass the reviewed commit hash. Otherwise pass the reviewed source-bundle SHA-256 and retain that bundle/hash in deployment evidence.

```powershell
# The publication role must be assumed with temporary credentials.
.venv\Scripts\python.exe -m scripts.publish_policies publish --account <account-id> --bucket <bucket-name> --poc <poc-id> --profile <publisher-profile> --revision <reviewed-revision> --approved
```

6. Enter common outputs and immutable ECR image URI in the engine private variables. Keep both feature flags false. The scanner uses unreserved Lambda concurrency and an expiry-bounded DynamoDB lease in the existing delivery table. An overlapping invocation skips scanning and reporting. Present an engine plan for approval before applying.

```powershell
terraform -chdir=infra/engine plan -out=engine.tfplan
terraform -chdir=infra/engine show engine.tfplan
# Execute only once that exact deployment receives explicit approval.
terraform -chdir=infra/engine apply engine.tfplan
terraform -chdir=infra/engine output
```

At this point the workflow is inactive and ready for approved standalone-account resource testing.

## Independent policy updates

YAML in Git is the policy source of truth. One file per supported resource type contains an unfiltered inventory rule and candidate filters. Any approved new detection rule using the supported value/boolean filter grammar can be published through S3 without updating the image. Each scan selects one complete manifest, verifies all object versions/checksums and keeps the selection for retries. Invalid releases produce incomplete-scan evidence and suppress writes. Matching rules are listed in the report.

For approved rollback, run `scripts.publish_policies rollback` with the previous `--manifest-version` and the same account/bucket/poc/profile options and explicit approval. All active and prior approved release files must remain available for rollback. The scanner has read-only policy access. New resource types, new SDK permissions, reporting schema changes and runtime upgrades follow the normal reviewed code/infrastructure release process.

## IaC owner tags

Use explicit tags for instances, root EBS volumes, standalone EBS volumes and EIPs. Existing nonblank owner tags, including invalid values, are preserved. The optional Custodian writer requires an exact approved creator mapping, allowlist, matching POC tag and a live recheck of the resource. Its role receives scoped CreateTags only after the approved feature enablement.

When an external owner tag is managed centrally, apply the narrow lifecycle exception for `tags["owner"]` to applicable Terraform resources. For an implicit root volume select one tested provider-supported mechanism (e.g. `volume_tags` with `ignore_changes = [tags["owner"], volume_tags["owner"]]`) and validate the exact provider behavior before enforcement. Supply compliant create-time values for all new resources and replacements. The dedicated POC provisioning role requires a nonempty owner request tag and Mumbai for the three supported creation APIs. Its scope is the dedicated role; no existing account-wide policies are attached or altered.

## Report limitations and later testing

Current state is the actual scan observation, including weekends. Simulated manual dates affect the IST calendar comparison; they do not recreate historical resource state. Creation events are correlated by resource ID; unknown time/creator remains unknown. Rates are public regional estimates, and unsupported prices remain unknown. The report counts independent resources once. Storage and allocated IP charges continue if an instance stops. No paid CloudTrail trail, Config, NAT or continuous EC2 compute is required by the governance service.

The [targeted fixture and testing plan](docs/05_Targeted_Test_Resource_Plan.md) covers the initial separately approved fixture group, state/relationship findings, owner mapping and scoped tagging, IAM enforcement, Terraform drift and cleanup. The fixture plan uses independent state under `infra/fixtures`. Review the saved plan and cost estimate before creating resources, and obtain a distinct approval before each new workflow invocation or mutation.

## Cleanup

Review destruction plans individually with the user. Disable the schedule first, export approved evidence, remove any separately approved fixtures, then review removal of the engine and common stacks in their actual state. The S3 bucket and ECR repository are deliberately protected from force deletion. Delete only confirmed POC-owned objects/versions and images as separate approved operations before removal. Preserve existing email identities when reused and all unrelated account resources.
