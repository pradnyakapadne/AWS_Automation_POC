# Cloud Custodian standalone AWS ownership POC

EventBridge Scheduler runs one container-image Lambda daily at 17:30 Asia/Kolkata, including weekends. It uses native Cloud Custodian managers to discover eligible resources, reports missing ownership and operational state, optionally applies a verified creator's approved email, and sends one consolidated SES email. CloudWatch Logs records execution outcomes. This README describes the approved simplified design; `docs/` is preserved historical documentation.

## Scope and configuration

The standalone account boundary applies throughout. Mumbai (`ap-south-1`) is the only regional workload scope. Global-service endpoints are used solely for eligible global resources. No account expansion or administrative governance services are in scope.

| Service | Native Custodian types |
|---|---|
| EC2 | `ec2` |
| EBS | `ebs`, `ebs-snapshot` (owned snapshots only) |
| Elastic IP | `elastic-ip` (alias `network-addr`) |
| EKS | `eks`, `eks-nodegroup` |
| ECS | `ecs`, `ecs-service`, `ecs-task`, `ecs-task-definition`, `ecs-container-instance` |
| S3 | `s3` (Mumbai general-purpose buckets) |
| RDS | `rds`, `rds-cluster`, `rds-snapshot`, `rds-cluster-snapshot`, `rds-proxy`, `rds-global-cluster`, `rds-param-group`, `rds-cluster-param-group`, `rds-subnet-group`, `rds-subscription`, `rds-reserved`, `rds-db-shard-group` |
| DynamoDB | `dynamodb-table` |
| ELB | `elb`, `app-elb` (ALB/NLB/GWLB), `app-elb-target-group` |

The pinned Custodian version lacks a reviewed native tag-inspection path for `dynamodb-backup`, `s3-directory`, `eks-addon` and `eks-fargate-profile`. These are explicitly reported as unsupported unless excluded. Other service types and workload regions cannot be added through configuration. Global RDS clusters are inventoried once and report-only.

Edit `config.yml` using the documented three sections. `coverage.mode: all` scans the nine-service scope above; `selected` requires `include` to contain exact listed type names. `exclude` takes precedence. Unknown or duplicate names are rejected. `compliance.tag_key` defaults to `owner`; `CreatedBy` is also supported for automatic verified-creator tagging. Other tag keys may be checked with `auto_tag: false`. `report` flags control the resource detail sections, with coverage and errors always reported.

Any nonempty owner is preserved. Empty/absent owners can be auto-tagged only when the infrastructure write switch is enabled, the config requests writes, the precise creation event and approved IAM-user mapping are verified, and the native tagging API is reviewed. Readiness is checked again immediately before the write and the observed result is verified after it. Whitespace-only owners and known IaC ownership conflicts are reported for review. No existing tag is silently replaced. Where safe tagging or creation evidence is unavailable (including S3 whole-tag-set writes, ECS clusters with reusable IDs, EKS node groups and RDS auxiliary resources), report the gap. CloudTrail event history covers 90 days; bounded lookup and ambiguous events can leave resources unresolved. The application never guesses identities from role session names.

Use the existing private Terraform variables mechanism to supply `account_id`, `image_uri`, `sender_email`, `recipient_emails` and `identity_map`; leave `enable_schedule` and `enable_owner_tag_write` false for the first approved cutover. The latter is an authorization gate in addition to `config.yml`. The existing SES sender/recipient are verified and the account is in the SES sandbox. Reuse them. Keep actual emails, mappings, state and plan values private.

## Local checks

Run on the local development branch (no AWS calls from these checks):

```powershell
docker build --platform linux/amd64 --provenance=false -t cloud-custodian-poc:local .
docker run --rm --network none --entrypoint python cloud-custodian-poc:local -c "from src.handler import validate; print(len(validate()), 'resource policies validated')"
terraform fmt -check infra infra/cicd
terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra validate
terraform -chdir=infra/cicd init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/cicd validate
```

The base image digest and hash-pinned dependencies are embedded in the image build. The application CI runs the dependency advisory audit separately. Native policies are constructed from the reviewed scope in `src/handler.py`, using the pinned Custodian registry, so there is no separate policy publication step.

## Independent GitHub Actions workflows

- **Application:** a source/config/policy/Docker/dependency change triggers offline CI on main and pull requests. For an approved release, dispatch `application.yml` on main with `operation=publish` and the individual approval reference. The protected environment validates and pushes the immutable `scanner-<commit>` image to the existing ECR repository. Review the verified digest before separately dispatching `operation=deploy` with the approved digest. The workflow verifies the commit tag, calls Lambda `update-function-code`, waits for success and verifies the resolved digest. For approved rollback, dispatch `operation=rollback` with the prior ECR digest. No Terraform is run.
- **Infrastructure:** changes under `infra/` trigger formatting and validation. An approved manual dispatch uses `poc-terraform-plan` to produce a saved private Terraform plan against `state/runtime.tfstate`. Review the exact private plan and checksum before approving `poc-terraform-apply`. The workflow retrieves the exact S3 version, rejects state/config changes or destructive plans and verifies convergence. The existing ECR, Lambda and scheduler identities must already be migrated. The separate `infra/cicd` bootstrap is operator-managed. Application and infrastructure deployment share a concurrency group, and both use OIDC with exact repository/environment matching.

## Reviewed migration proposal — no live operation implied

Current source before simplification is commit `bc07bdc`. The retained runtime is the two-Lambda POC with the existing schedule disabled and owner-tag writes disabled at the latest read-only inspection. The first operation after local review is an approved read-only preflight to confirm those facts, account/region, ECR digest, SES identity, current state object versions and the private approved mapping. Do not infer state from source deletions.

1. Keep the existing schedule disabled. Freeze release jobs and preserve the prior Lambda image/configuration, policy objects and state versions. Use a clean checkout of the prior commit for the legacy Terraform roots. Retain encrypted backups of all three states and private configs, with S3 version IDs and hashes outside Git. The existing private S3 state bucket, OIDC provider and state lockfiles remain in use.
2. In a separately approved state migration, move the retained resource records from the two existing remote states into `state/runtime.tfstate`. The exact unchanged addresses are:

   | Existing state | Resource addresses to move |
   |---|---|
   | `state/common.tfstate` | `aws_ecr_repository.scanner`, `aws_ecr_lifecycle_policy.scanner`, `aws_ecr_repository_policy.scanner` |
   | `state/engine.tfstate` | `aws_cloudwatch_log_group.scanner`, `aws_iam_role.scanner`, `aws_iam_role_policy.scanner`, `aws_lambda_function.scanner`, `aws_scheduler_schedule_group.poc`, `aws_iam_role.scheduler`, `aws_iam_role_policy.scheduler`, `aws_scheduler_schedule.eod` |

   Prepare `terraform state mv` operations on private local copies of the pulled states, checking resource IDs and all records before writing any S3 state. Preserve the legacy state lineages and serials, incrementing as Terraform requires. Verify the new runtime state before reconciling the source states; no simultaneous applies while ownership is in transit. Do not use `terraform state push -force`. Keep every obsolete resource in its original state for the later cleanup review. The absent legacy owner-write policy is not moved; if a fresh preflight finds it, reconcile its exact record before planning. Populate a new private `config/runtime.tfvars.json` from the approved old variables, making flags false. Use the current digest initially. All state and config writes require explicit approval.
3. Review the `infra/cicd` bootstrap change. It reuses the state bucket, OIDC provider and existing image/plan/apply roles. Separately approve scoped updates for the three role policies to access the new state key and permit the approved runtime operations. Keep the obsolete policy-publisher role until cleanup; do not apply an unreviewed full bootstrap plan that would delete it. Terraform's apply role cannot update Lambda image code. Keep the GitHub release gate closed until state and role verification and protected main-only reviewers are confirmed.
4. Obtain separate approvals to publish the new image through the application workflow and apply an exact runtime Terraform plan (schedule and tag-write permissions remain disabled). The existing Lambda name, ECR repository, scheduler group and log group must be retained. Terraform introduces a bounded Lambda asynchronous invocation configuration and updates permissions, environment, timeout and scheduler target. Its image URI uses `ignore_changes = [image_uri]`, so subsequent application-only deploys are independent. Reject replacement or deletion of existing retained resources. The old application cannot run against the new environment; keep schedule disabled throughout the configuration/image transition.
5. After the exact image digest is approved, deploy via the application workflow. Perform an individually approved representative read-only smoke invocation and verify email, nine-service coverage, runtime headroom, status and error reporting. If the whole eligible scan cannot reliably fit within 900 seconds, review a single scheduled ECS Fargate task as a separate design/approval before broad operation. No automatic fallback provisioning. During the first cutover, restoring the legacy image also requires restoring its previously recorded environment, role policy and workflow target through an approved operator rollback. Subsequent simplified image rollbacks use only the prior compatible digest.
6. Separately approve the guarded owner-write permission and private config update, then the actual write-enabled smoke run using known compliant, verified-creator and unresolved resources. Confirm preserved ownership, IaC conflict reporting, exclusion behavior, failed/inaccessible type reporting, email delivery and runtime. If needed test `auto_tag=false` via its own approved application release. After verification, separately approve activation of the existing 17:30 IST schedule and monitor the first scheduled run. Do not create an additional schedule.
7. Once replacement behavior and rollback are verified, propose a separate cleanup plan for the legacy reporter Lambda and its role/policies/log group, Step Functions and its role/policy/alarm, the application DynamoDB table, application policy/evidence bucket and old publisher/provisioner roles. Preserve historical evidence as agreed before any bucket deletion; the bucket is versioned and has `force_destroy=false`. Use the original states/checkout and an explicitly reviewed removal configuration, with no recreations of moved resources. Do not apply the original common/engine definitions against states from which resources were moved. Confirm no other consumers before deletion. The Terraform state bucket, lockfiles, ECR, existing workloads, SES identity and all unrelated resources are retained. No fixture infrastructure is created.

Each AWS change, publication, schedule activation, live test, tag write or cleanup requires its own explicit approval with exact reviewed plan/artifact, operational effects and five-day incremental cost. The current Lambda concurrency quota is 10, so reserved concurrency remains unconfigured; the daily invocation and pre-write re-read reduce overlap risk. Asynchronous retries are bounded, and duplicate email remains possible after an uncertain send. Native Custodian enumeration can still consume the remaining Lambda runtime despite SDK timeouts; the representative scan and reporting headroom are a deployment feasibility gate. The report flags partial coverage, unknown tags, unsupported types and unscanned types, and bounds email size with a truncation notice. SES sandbox sending restrictions continue to apply.
