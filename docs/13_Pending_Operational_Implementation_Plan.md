# Pending operational implementation plan

**Scope:** existing standalone AWS account in Mumbai (`ap-south-1`), Phase 1.  
**Planning date:** 23 December 2026.  
**Status:** CI/CD local development completed using the confirmed public GitHub Free repository. Hosted CI, AWS bootstrap, state migration and release verification are pending. Recurring schedule activation and operational owner tagging require separate approvals before any AWS mutation or live test.

## 1. Starting point and objective

The functional Cloud Custodian POC and fixture cleanup are complete. The common and engine stacks remain deployed, using the approved ECR image, S3 policy release, Lambda functions, Step Functions, DynamoDB, SES and CloudWatch. The five manual workflow executions and the scoped owner-tagging demonstration succeeded. The two temporary owner-write targets and other test fixtures have been deleted. Both `enable_schedule` and `enable_owner_tag_write` remain false in the private engine configuration and retained Terraform outputs.

| Pending area | Existing implementation | Target outcome |
|---|---|---|
| CI/CD | Local validation/build scripts, a manually triggered GitHub Actions offline validation workflow file, manually approved ECR/S3 publication and Terraform deployment | Reproducible hosted validation and approval-gated artifact publication and deployment, with verified releases and rollback |
| Daily reporting | Existing disabled EventBridge schedule at 17:30 IST every day | Approved recurring read-only scan and one consolidated report per scheduled run |
| Automatic owner tagging | Tested guarded write capability, exact IAM resource scope, verified creator mapping during the earlier demonstration; now disabled | Approved operational owner mapping and exact resource scope, verified automated tag writes with audit reporting |

The hard standalone-account boundary applies throughout. Preserve the existing AWS account plan, existing workloads, private evidence, deployed governance resources and reused SES identity. No new workload resource is necessary for the pipeline or schedule. Each resource creation, publication, Terraform apply, schedule activation, tag-write configuration, live invocation and cleanup requires the user's explicit approval after presenting its exact scope, estimated five-day cost and operational effect. Workflow dispatch is an execution mechanism; the approval record must identify the reviewed operation and artifact/plan.

## 2. Recommended implementation sequence

```mermaid
flowchart TD
    A[Confirm repository, approval model and scope] --> B[Develop CI/CD and owner guards locally]
    B --> C[Offline tests and hosted CI validation]
    C --> D[Separately approved CI/CD AWS setup]
    D --> E[Approved artifact publication and Terraform deployment]
    E --> F[Approved read-only daily schedule test]
    F --> G[Pause scheduler if active, with approval]
    G --> H[Review and approve owner-write scope and configuration]
    H --> I[Approve one manual tagging test and verify]
    I --> J[Review final operational configuration]
```

Use GitHub Actions in the currently designated repository [AWS_Automation_POC](https://github.com/pradnyakapadne/AWS_Automation_POC). The earlier bootstrap must be retargeted to this exact repository only after the deployment environment protections are verified. The [CI/CD local implementation guide](14_CICD_Local_Implementation_Guide.md) describes the prepared workflows and bootstrap.

## 3. Workstream A — CI/CD pipeline

### A1. Establish the source repository and approval model (local preparation)

1. Repository owner, name, public visibility and GitHub Free plan are confirmed. Establish the `main` branch, authorized maintainers and approval responsibilities. Obtain approval for external source publication.
2. Review the tracked file inventory and existing `.gitignore` before the first commit. Include source, YAML policies, Terraform module definitions, dependency and provider locks, examples, workflow files, tests and documentation. Keep `*.tfstate*`, saved plans, actual `*.tfvars*`, owner mappings, recipient details, credentials, raw evidence and build artifacts out of Git. Check documentation and source for private values before pushing. Use only synthetic variables in test jobs.
3. Establish a review path for source code and a distinct approval path for AWS publication and deployment. Workflows that mutate AWS run only from an explicitly approved reviewed commit/release. Retain a private record of approval, expected scope, artifact digest or plan hash, account, region and cost.
4. Configure the required-reviewer protections for the public repository using GitHub Free. Restrict deployment branches to `main`, disable administrator bypass and verify the exact protected environments before enabling release jobs. If a protection is unavailable, use the authorized operator's reviewed manual procedure. [GitHub deployment environment documentation](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

**Deliverables:** reviewed Git repository/file layout, branch/review policy and approval model. AWS changes during this step are zero.

### A2. Extend the existing offline CI workflow

The existing `.github/workflows/local-validation.yml` already defines a manual validation workflow. It has never been used to perform the POC's AWS deployment. The new workflow should run on reviewed pull requests and changes to the main branch, while retaining a manual trigger.

1. Pin the approved GitHub Actions versions, Python 3.12, Terraform 1.15.6, AWS provider lock and reviewed container base digest.
2. Configure a small Linux x64 runner, minimal `contents: read` permissions and a job timeout/concurrency control.
3. Install hash-locked dependencies and run Python unit/integration tests with mock AWS responses; validate all supported policy files and reject unsafe actions or unsupported resource types.
4. Run `terraform fmt -check`, initialization with backend disabled, validation and mock tests for common, engine and fixtures. Include synthetic negative test cases for invalid owner write settings and scheduler defaults. CI must use explicitly synthetic input values.
5. Build the reporter ZIP and Docker scanner image, run the scanner import/network-disabled smoke test and validate the reporter package and synthetic report. Run the public dependency advisory audit as a separate local/hosted check when its endpoint is available.
6. Record the source revision, build logs, Python/TF test outcomes, policy validation and artifact IDs/hashes. Use small, short-retention artifacts. A failed test blocks a release.

```mermaid
flowchart LR
    A[Reviewed source change] --> B[Unit tests and policy validation]
    B --> C[Terraform mock tests]
    C --> D[Docker image and reporter ZIP build]
    D --> E[Smoke tests and release metadata]
```

**Acceptance:** local workflow validation and one permitted hosted CI run pass; logs contain no private configuration; no AWS credentials available to validation jobs. Expected current regression baseline is 17 Python tests, three tagging subtests, six Terraform mock tests and nine action-free policies. The additional owner-scope tests in Workstream C may increase these counts.

### A3. Prepare the Terraform remote-state approach

Common and engine currently have independent local `.tfstate` files, approximately 42 KB and 36 KB. A GitHub-hosted runner does not have those state files. A hosted Terraform apply therefore requires a secure shared state backend before it can safely manage the existing stacks. Do not initialize an empty backend and apply against deployed stacks.

1. Prepare a small independent bootstrap Terraform module for a dedicated private S3 state bucket in the same account/region. Reuse a suitable approved private state backend if one already exists. The current report-and-policy bucket has a separate evidence lifecycle and remains dedicated to governance.
2. Configure S3 versioning, encryption using SSE-S3, public-access blocking, bucket-owner enforcement and HTTPS-only access. Separate `state/common.tfstate` and `state/engine.tfstate` keys. Use Terraform S3 lockfiles (`use_lockfile = true`) and scoped get/put/delete on the lock objects only. Protect state object versions from routine CI deletion. The fixture state remains separate and outside the automated deployment path.
3. Keep actual private variables in a restricted configuration store or authorized encrypted GitHub secrets where supported. Use private short-retention storage for reviewed saved plans; raw `terraform show -json` and saved plans contain sensitive values. Only the minimum redacted plan summary, plan hash and test outcomes belong in CI logs. Use a separate, short-expiry private plan-artifact prefix with scoped access; preserve the state prefix independently.
4. Generate a read-only bootstrap plan and present the exact S3 resources/policies and five-day charges. Obtain approval before creating the bucket or modifying an existing backend.
5. After the backend exists, back up each existing local state securely. Review state lineage/serial, managed IDs and outputs. Configure the existing S3 backend examples in `infra/common` and `infra/engine` with their approved keys. Migrate one stack at a time using `terraform init -migrate-state` only after approval for the exact state migration. Preserve the originals privately. Verify the migrated state, exact resource IDs, digest/policy references and disabled feature flags. Produce a fresh read-only plan from the remote backend and require zero infrastructure changes before confirming migration.

Terraform documents the S3 backend's optional native locking and recommends bucket versioning for recovery. [Terraform S3 backend](https://developer.hashicorp.com/terraform/language/backend/s3).

**Acceptance:** both existing stack states are migrated/verified without workload or governance replacement; locks work; plan demonstrates no unexpected changes. If backends remain local because the user chooses an operator-run deployment, keep CI and reviewed local Terraform as the interim mode.

### A4. Design GitHub-to-AWS authentication using OIDC

OpenID Connect (OIDC) allows an approved GitHub Actions job to obtain short-lived AWS credentials. This avoids storing long-lived AWS access keys in GitHub.

1. Perform approved read-only IAM preflight to check for an existing GitHub OIDC provider and role conflicts. Prepare a reviewed Terraform bootstrap plan to create a provider only if necessary and scoped IAM roles. Use exact approved repository and branch/environment identity conditions, `aud=sts.amazonaws.com`, restricted session duration and approved release trigger. Grant `id-token: write` only to the trusted release job. The ordinary PR validation job receives no AWS authentication.
2. Separate the roles by operation. Verify exact resource ARNs, allowed actions and trust. Use minimal AWS IAM scope and existing resources. The dedicated IAM provisioner role tested previously is for create-time workload owner enforcement and is independent of CI/CD roles.

| Proposed role | Approved purpose / permission boundary |
|---|---|
| CI image publisher | ECR authentication and layer upload/`PutImage`/describe only on the existing private scanner repository; `GetAuthorizationToken` requires the account-level API permission |
| CI policy publisher (optional separately approved release path) | Scoped reads/writes under the existing S3 policy prefix to publish/verify/activate a release, reusing the existing publisher procedure and adding a distinct narrowly trusted OIDC role if needed |
| Terraform plan role | Approved remote state read and lock permissions, required read-only describe APIs for common/engine with account/region guard, write only the restricted plan-artifact prefix |
| Terraform runtime release apply role | State lock/read/write, required reads, update the approved existing scanner or reporter Lambda package/code, and narrowly necessary supporting artifact reads; human operator handles wider infrastructure/IAM changes under a separate plan |

3. Confirm IAM role permissions against the actual provider operations. Restrict routine CD to the existing two Lambda code updates and approved artifact references. Guard plan JSON to reject resource replacements/deletions, changes to IAM, schedule, ownership configuration, workload resources or broader infrastructure. Introduce any broader infrastructure deployment permission only through a separately reviewed operator-led approval. The pipeline must retain current approved flags during code-only updates, including once schedule/owner operation is later enabled.
4. Present exact planned IAM creations/changes and trust relationships for approval before applying. Verify the federated identity with a separately approved read-only STS test. No publishing, deployment or live invocation is authorized by the IAM setup approval alone.

GitHub recommends restricting AWS trust with OIDC subject conditions, including protections on deployment environments. [GitHub OIDC integration with AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

### A5. Implement approval-gated build and publication

1. Define a release workflow triggered only by an approved reviewed commit and operation. Pin the source revision. Build the exact Linux/AMD64 scanner image and reporter ZIP once; test the same artifacts before publication. Use a unique immutable ECR tag based on the revision and capture Docker image ID, pushed digest and ZIP SHA-256. Keep the tested image archive/ZIP and verification metadata private and short-lived until publication/deployment.
2. Present the reviewed release details and estimated ECR storage/requests for a publication-specific approval. Upload only the authorized image to `custodian-poc/scanner` and verify that the immutable tag and digest identify the same tested artifact. Preserve the previously deployed image tag/digest for rollback.
3. For changes limited to supported detection rules, use the independent S3 release workflow with the existing `scripts.publish_policies.py`: validate all three files, verify exact S3 version IDs/checksums, activate the complete manifest last, record the release and read back. Every actual S3 publication or rollback receives separate approval from Docker image publication. The existing active policy release remains available until an approved policy change is required.
4. Retain safe build metadata and exact digest/release information; avoid raw secret or Terraform plan dumps in logs.

**Acceptance:** one approved test release can produce an artifact with reproducible metadata and verify its ECR digest. No policy update is required merely to release scanner code. Policy-only changes continue to be independently published from the reviewed YAML source.

### A6. Implement approval-gated Terraform delivery and verification

1. Feed the new image digest into the engine's approved private variables. Rebuild/update the reporter ZIP separately when reporter code changes. For placement in the common stack, use the exact ZIP and existing source hash mechanism. Use the current approved variable configuration for account, scope, policies, email, schedule and ownership; those feature settings may not change during a routine artifact deployment.
2. Run a Terraform plan against the appropriate existing backend with locking and controlled plan-role credentials. Save the exact plan in the protected private plan location. Produce a sanitized scope summary and SHA-256. Validate that the only intended runtime change is the in-place scanner image or reporter ZIP update. Separate a broad infrastructure plan for human/operator review if any change exceeds the routine code-release gate.
3. Obtain **separate explicit deployment approval** for that plan hash, affected function and expected cost. Approval must occur before the apply role is used. Confirm the approved commit/digest, exact saved plan and still-current remote state; reject stale plans or changed scope. Use a private deployment environment with the agreed protection model or the authorized local operator if the repository plan does not support the required gate.
4. Apply only the approved unchanged plan, with Terraform state locking and workflow concurrency. Validate the Lambda state, update status, package/image digest, original runtime IAM, active policy release, schedule state and owner configuration. Use a read-only refresh to verify the resulting state. Record outputs and sanitized logs.
5. Request approval for one separate manual **read-only** smoke workflow and SES report. Confirm the same inventory and tag values and expected policy release, then verify S3/SES evidence.
6. Define rollback: use the previously approved digest/ZIP and a newly reviewed Terraform plan; review exact changes and cost, obtain approval, apply and verify. Independent policy release rollback uses a previous active-manifest version and its exact references. Keep execution and rollback gates distinct.

**CI/CD completion criteria:** hosted CI passes; approved source revision and artifact hashes traceable; OIDC trust and narrow roles verified; existing states safely accessible and locked; at least one approved publication, runtime deployment and separately approved read-only smoke test succeed; rollback can be planned; status updates/evidence documented. If the approval-gate feature requires a GitHub plan upgrade, review this with the repository owner and obtain authorization before purchasing anything.

## 4. Workstream B — Activate and validate daily reporting

The scheduler already exists. The intended cron is `cron(30 17 * * ? *)`, timezone `Asia/Kolkata`, flexible window off, including weekends. It targets the existing Standard Step Functions workflow `custodian-poc-eod` and injects the scheduled timestamp. The scanner derives a stable scheduled run ID, and DynamoDB protects against overlap and duplicate report sends. No new scheduler, Lambda function, workflow, database or workload is required.

### B1. Local and read-only preparation

1. Verify the actual active policy manifest, scanner image/configuration, reporter recipient, SES identity and quota, scheduler state and workflow target. Review existing account inventory without altering it. The latest closeout evidence has the original stopped EC2 and attached EBS; recheck at activation time rather than assuming that snapshot is current.
2. Test scheduled event parsing, timezone/date, deterministic run ID, stale schedule rejection, overlap handling and delivery idempotency offline. Check that a retry cannot produce a second report for the same scheduled run. Confirm the runtime owner-write flag is false and inventory-only role is restored.
3. Confirm desired reporting duration with the user. A recurring cron continues daily until disabled or an approved end time is configured. The five-day estimate assumes five scheduled runs, one authorized recipient and small inventory. Present how recurrence will stop if the first validation fails or the approved test window ends.

### B2. Review and separately approve activation

1. Prepare a private engine variable overlay with `enable_schedule=true`, retaining `enable_owner_tag_write=false`. If Workstream A migrated state, use the approved remote backend; otherwise use current operator-controlled local state.
2. Generate a read-only Terraform plan. Expected scope is one in-place scheduler state update from `DISABLED` to `ENABLED`, plus its output. Verify no Lambda package changes, owner-write changes or other resources in the plan. Review hash, timing, recipient and projected five-day cost.
3. Obtain explicit approval for schedule activation, including the scheduled invocations and email deliveries allowed during the approved window. Apply the exact reviewed plan. Validate scheduler state, cron/timezone, target, approved recipient and owner-write flag. Confirm no unexpected earlier execution occurred.
4. Observe the first 17:30 IST scheduled execution through completion. Verify `mode=scheduled`, correct report date/run identity, selected policy version, all three source statuses, resource counts and cost estimates against read-only observations. Confirm one matching S3 report and `SENT` delivery record, SES Send/Delivery metrics and absence of duplicate sends during the approved window. Recipient can separately confirm inbox receipt. Monitor for failures and the existing workflow alarm.
5. Report first-run and five-day observation results. A failed or incomplete run is investigated before any approved retry. Where the user wants a temporary validation window, generate the separately reviewed disablement plan and obtain approval to return `enable_schedule=false`. For ongoing reporting, record the accepted recurring scope and schedule.

**Acceptance:** an actual scheduled invocation is verified at the expected time with the approved read-only configuration, one complete report, one email and correct costs. The monthly operational decision is documented. EventBridge Scheduler prices invocations by volume, and Step Functions and Lambda are metered by workflow transitions and compute/request usage. [EventBridge pricing](https://aws.amazon.com/eventbridge/pricing/), [Step Functions pricing](https://aws.amazon.com/step-functions/pricing/), [Lambda pricing](https://aws.amazon.com/lambda/pricing/).

## 5. Workstream C — Enable operational automatic owner tagging

The previous live test verified automatic tags on two exact fixture IDs, which were later destroyed. The operational scope must be chosen independently. Existing unrelated workload resources remain read-only unless their owner and scope are explicitly approved for tagging. Verify CloudTrail evidence and current tag state for every proposed target.

### C1. Confirm the owner governance rule and exact scope

1. Agree which existing or newly created POC-managed EC2, EBS and EIP IDs may be tagged, their intended workflow scope, and whether the first operational rollout handles absent owner tags only. Recommended initial rollout uses absent-only scope with exact IDs and matching `poc_id` already present. Approve any future target onboarding separately. Normal IaC-provisioned resources still receive explicit owner tags at creation using the dedicated preventive IAM role where appropriate.
2. Use read-only authorized creation history to correlate successful creation events with actual resource IDs and exact creator IAM/STS ARN. Preserve unknown or conflicting provenance as a finding. Validate the mapping from each approved creator principal to an approved email. Store the real identity map and email allowlist privately; use placeholders in source and tests.
3. Review exact target IDs and expected before/after values. Preserve every existing nonblank owner. The current implementation can report missing, empty and whitespace values; absent-only authorization should write only truly absent tags. Empty/whitespace write cases need an explicitly reviewed scope and policy before enabling that behavior. Dynamic account-wide tagging or a broader resource-ARN policy is a separate scope decision.
4. If there is no eligible resource, use the existing historical successful tagging evidence and wait for an approved target. An optional new test fixture requires separate creation, tagging and cleanup approvals with the cost below.

### C2. Align application guard with IAM scope before operational rollout

The existing Terraform IAM write policy requires an exact approved resource ID list, region, POC tag, approved owner value, exclusive `owner` key and optional absent-only condition. The deployed application checks the matching POC tag and missing status before calling Custodian. The runtime currently lacks a separate exact-ID allowlist and absent-only check matching Terraform authorization. An eligible-looking POC resource outside the exact grant could therefore attempt an unauthorized write and turn the scan partial. Operational hardening must explicitly prevent that attempt.

1. Prepare local changes to pass the approved exact resource IDs and absent-only mode into the scanner environment from Terraform (e.g. `OWNER_WRITE_RESOURCE_IDS` and `OWNER_WRITE_REQUIRE_ABSENT`). Make the disabled behavior safe with empty scope and fail closed if writes are enabled without valid mapping/allowlist/IDs. Avoid exposing private mapping values in logs or source control.
2. Reuse scanner `apply_owner` and existing normalized records. Before invoking any tag action, check exact ID membership, approved region/account, matching POC tag, approved mapping and scope mode. For absent-only mode, skip an existing empty/whitespace owner and report the finding. Re-read the resource immediately before the actual action and verify the exact owner immediately afterward. Keep the IAM grant equally narrow; application checks and IAM authorization complement each other. Preserve the original finding, current owner status, action and reason in reports.
3. Preserve the existing stale-event and incomplete-scan write suppression. If an earlier write errors, the existing scanner suppresses further writes and records a partial result; verify and reconcile actual changes before any additional approved run. An already-populated owner must remain untouched.
4. Add synthetic regression tests for an approved missing owner, existing nonblank owner, outside-POC target, outside exact ID scope, absent-only blank/whitespace, unknown/conflicting creator, failed/incomplete/stale scan, successful write/readback, denied write and repeated invocation. Check exact IAM ARN boundaries and request-owner conditions using Terraform mock tests. Verify the schedule remains disabled by default and CI code-only release guards remain intact.
5. Run full local validation. Since this modifies scanner code, rebuild the scanner image, publish the reviewed image to ECR and deploy its new digest via Workstream A after separate publication and deployment approvals. Both operational flags stay in their approved disabled validation state during that release; test via an independently approved read-only scan if required. This scanner hardening adds no new long-running resource; incremental release storage/run estimates are included in Workstream A's two-image allowance.

### C3. Enable only the approved owner-write configuration safely

Before enablement, pause the schedule if it is active, through a separately reviewed and approved plan. Verify no active scan/lease is running and schedule is disabled. This prevents a scheduled invocation writing tags before the separately approved manual tag test. If scheduled reporting has already been accepted, agree the temporary interruption and later restoration with the user.

1. Prepare a private engine variable overlay containing `enable_owner_tag_write=true`, `owner_write_resource_ids` with the exact reviewed target IDs, `owner_write_require_absent=true`, approved `owner_allowlist` and `identity_map`. Keep `enable_schedule=false` for the controlled test. Example values must remain synthetic in source. The previously deleted test IDs must not be reused.
2. Generate and inspect the engine Terraform plan. Expected scope after the hardening release is adding the single temporary scoped inline policy `guarded-owner-write` and updating the scanner Lambda environment in place. Validate region `ap-south-1`, exact target ARNs, matching `poc_id`, current absence of `owner`, exclusive tag key, approved values, and original role restrictions. If the feature gate or plan differs, review the plan before seeking approval.
3. Obtain separate explicit configuration-deployment approval for the exact plan and scope. Apply, verify role and mapping settings, image digest, schedule disabled, unchanged original tags and no workflow invocation.
4. Obtain separate explicit approval for **one** scoped manual owner-tagging workflow. Verify creation evidence, scope, fresh timestamp and target tag absence immediately before running. Monitor workflow, direct readback and report. Verify that each valid final owner is applied only to the approved targets, all other user/workload tags and states remain intact, and CloudTrail CreateTags evidence matches the exact scanner role, key/value and IDs. Verify S3 policy outputs and report, known costs and SES delivery.
5. Record completed acceptance and reconcile tag values on any failure. Prepare a separately approved rollback plan to disable owner writes, clear mapping/scope, remove the inline policy and preserve already applied owners if the test is complete or behavior is undesirable. Requests to remove or change owner tags themselves require separate approval.

### C4. Agree the final combined operational mode

Review the successful controlled tagging result. The user chooses whether the retained daily operation is reporting-only or reporting plus scoped auto-tagging. With recording-only mode, restore the disabled owner-write baseline before restoring any approved schedule. With tagging-enabled daily operation, confirm the exact ongoing target scope, approved mapping, continuing permissions, expected recurring write effects and costs. Approve schedule reactivation under that exact configuration and verify the first scheduled report. Newly created resources outside the approved list are reported, with create-time tag enforcement through the dedicated role. Subsequent additions to the approved exact scope receive separate review and authorization.

**Acceptance:** operational code guard and IAM match; one manually approved live run demonstrates only the reviewed eligible owner changes; report retains original findings and verified final owner state; future recurring behavior is explicitly approved; existing workload protection and cost estimates reconcile.

## 6. Five-day incremental cost estimate (USD)

All AWS estimates are before credits, taxes, unrelated workload charges and account-wide free allowance. GitHub billing is separate from AWS credits. The estimates are for the initial small POC size and a 120-hour observation window; they are planning allowances rather than spending caps. Verify current account/service eligibility and actual metering before deployment. The existing inactive governance estimate remains approximately $0.04–$0.06 for five days. Test fixtures from the completed POC are removed. The original unrelated EBS volume continues its own workload charge.

### A. CI/CD

| Item (five-day estimate) | Calculation/assumption | Estimated cost |
|---|---|---:|
| IAM OIDC and scoped roles | IAM/STS no separate service fee | $0.00 |
| Dedicated state and private plan storage | Up to 0.1 GB of versioned state/short-lived plans/artifacts, $0.025/GB-month × 5/30 | $0.00042 |
| Backend/plan S3 requests | Up to 500 PUT at $0.005/1,000 and 1,000 GET at $0.0004/1,000 | $0.00290 |
| Additional ECR images | Up to two approximately 0.22 GB unique images for the pipeline and scoped-owner hardening, $0.10/GB-month × 5/30 | $0.00733 |
| Additional approved S3 policy publication, if needed | Small release files, requests/version storage | <$0.001 |
| Artifact retrieval/data transfer across hosted runner/AWS | Small transfer allowance; charges depend on direction, size and account allowance | Up to $0.02 example allowance |
| **AWS pipeline incremental allowance** | One small release cycle plus owner hardening release, including backend | **Up to about $0.04** |

S3 and Mumbai rates use the previously reviewed [regional estimate](03_Deployment_Approval_Sequence.md); exact state/object/API quantities vary. The observed image was about 0.22 GB. IAM/STS have no separate service fee, private ECR charges for stored image data/transfers, and S3 charges by storage/requests/transfer. [AWS IAM introduction](https://docs.aws.amazon.com/IAM/latest/UserGuide/introduction.html), [ECR pricing](https://aws.amazon.com/ecr/pricing/), [S3 pricing](https://aws.amazon.com/s3/pricing/).

GitHub Actions estimate for the confirmed public repository: standard hosted runner usage is free. Short-lived public build artifacts contain only source-built, reviewed code/image data. Confirm current storage allowance and billing before any larger artifact use. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), [standard public runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

Historical illustrative example if a private metered repository is chosen later:

| Item | Assumption | Cost if the included allowance is exhausted |
|---|---|---:|
| Standard Linux x64 2-core runner | 60 total runner minutes over five days × $0.006/minute, for validation/builds/plans/approved releases | $0.36 |
| Private synthetic build artifacts | Up to 0.5 GB × $0.25/GB-month × 5/30 | $0.02083 |
| **Illustrative metered total** | Rounded allowance | **About $0.39** |

GitHub Free currently includes $12/month of eligible compute and 500 MB Actions storage. The above activity can cost $0 additional if sufficient entitlement remains. Actual runner timing, stored bytes and any requested paid GitHub plan determine charges. A private repository requiring native protected reviewers might require a different existing subscription; no paid plan upgrade is included in these estimates. [GitHub runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing), [included product usage](https://docs.github.com/en/billing/reference/product-usage-included), [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

### B. Scheduled reporting

| Item | Quantity | Five-day estimate |
|---|---|---:|
| Schedule configuration update | Existing resource, no new service | $0.00 configuration-only |
| Five scheduled scans and reports | Previously measured small workflow cost approximately $0.0005–$0.0006/run; includes Lambda, orchestration, SES and small evidence usage | ~$0.0025–$0.0030 |
| Five small Scheduler invocations | Reference $1/million calls before eligible free usage | ~$0.000005 |
| **Five-day scheduled operation** | Expected small inventory | **Approximately $0.003 incremental** |

Allow up to $0.05 incremental for the initial five-day window using the existing conservative under-$0.01-per-workflow estimate, including minor retries and evidence variation. Add the idle infrastructure estimate of $0.04–$0.06. One SES recipient per run is assumed, using the existing sending configuration; current à la carte outbound SES reference is $0.10/1,000 messages, while other SES plans differ. No change to the existing SES plan is proposed. [SES pricing](https://aws.amazon.com/ses/pricing/).

### C. Automatic owner tagging

| Item | Five-day estimate |
|---|---:|
| Scoped inline IAM policy and Lambda configuration | $0.00 recurring |
| Owner tag operation on approved existing resources | $0.00 direct resource-tag fee |
| One read-only preflight/smoke report and one separate manual tagging report | Approximately $0.001–$0.0012 for observed small runs, allow under $0.02 combined |
| Scheduled owner-enabled runs, if approved later | Already counted in the scheduled-run estimate; incremental tag/re-read overhead is small for the approved target count |
| **Operational tagging test allowance** | **Under $0.02** |

The planned code hardening image release is included in the Workstream A two-image estimate. There is no new workload resource cost when eligible approved resources already exist. If an optional controlled fixture is separately authorized, the earlier reviewed Mumbai rates imply approximately $0.12160 for one 8 GiB baseline gp3 volume held for five days and $0.60 for one allocated standard public IPv4 held for five days. Holding both for 120 hours costs approximately $0.72160; removing them sooner reduces actual metered usage. The previous two-target test already passed, so additional fixtures are conditional on a new agreed testing need.

### Combined planning allowance

| Component | Conservative five-day allowance |
|---|---:|
| Existing retained governance infrastructure | $0.06 |
| CI/CD AWS backend, image and release overhead | $0.04 |
| Five scheduled reports | $0.05 |
| Two additional controlled owner-testing reports | $0.02 |
| **AWS total, including existing governance** | **About $0.17** |
| GitHub Actions overage, if applicable | About $0.39 in the example, separate from AWS |
| Optional test workloads or paid GitHub subscription | Separately approved and excluded |

Typical small-inventory AWS usage may be closer to $0.05–$0.10 for five days (including the existing retained stack). The conservative total covers the stated small release/test workload and leaves allowance for incidental requests. GitHub usage can be $0 if included entitlement is available. Obtain a new estimate for larger inventories, longer runner time, additional recipients, multiple images, extended retention or a paid GitHub plan. Use the billing dashboard to verify actual charges and remaining credits through an approved read-only review.

## 7. Approval checklist (before every live change)

| Gate | Exact scope to present before approval | Estimated incremental five-day cost |
|---|---|---:|
| A | Public repository/hosted workflow setup and protection confirmation (external service) | Standard public runners $0; review artifact storage usage |
| B | AWS CI/CD state bucket and IAM/OIDC bootstrap resources, scoped policies and trust | Under $0.01 for small backend usage; IAM $0 |
| C | Existing state migration, one common/engine state key at a time; zero resource changes | Included in state request allowance |
| D | Each ECR image push or S3 policy release/activation; digest and exact object versions | ~$0.004 per 0.22 GB unique image/5 days; small policy release <$0.001 |
| E | Each reviewed exact CI/CD Terraform runtime release plan | No new ongoing compute by configuration alone; artifact/state costs above |
| F | Each separately approved manual smoke report | Under $0.01 |
| G | Activate daily schedule with read-only invocation window, recipient and stop/continuation decision | Approx. $0.003 for five runs, allowance <$0.05 |
| H | Pause/disable schedule before tag-write enablement, if active | $0.00 configuration-only |
| I | Enable exact reviewed owner-write IAM policy and three/further approved configuration settings on scanner | $0.00 recurring configuration cost |
| J | One scoped owner-tagging manual run | Under $0.01 |
| K | Final disposition: disable/revoke tag scope, or keep the approved owner scope; separately approve schedule activation/restoration | Recurring cost based on agreed run count and resource inventory |
| L | Any optional new fixture and later cleanup | Individually calculated and approved |

These gates are not blanket approvals. Before any AWS change, prepare the exact configuration/plan and cost, request approval and await the decision. Approval to enable a schedule covers only the reviewed recurrence and sending/writing behavior during the agreed window. Verify every deployment, actual workflow and configuration boundary before advancing to the next gate.

## 8. Decisions required before implementation

1. Confirm the authorized GitHub deployment reviewers and approval process for the public GitHub Free repository. Confirm permission to publish the reviewed source and configure required-reviewer protections.
2. Approve the proposed secure S3 remote-state backend and OIDC approach when its exact Terraform plan is prepared, or choose hosted CI with existing operator-controlled local apply until full protected CD is available.
3. Confirm the daily schedule's intended duration, timezone and recipients. Proposed existing value is 17:30 IST daily to the previously approved verified recipient, with read-only scanning initially.
4. Confirm the operational auto-tagging target IDs and explicit creator-to-owner mapping when available. Proposed initial write condition is absent owner only and specific approved POC-marked resources. Wider resource selection or blank-value tagging requires an agreed scope.

No AWS deployment, publication, state migration, scheduled execution or automatic tagging is performed by this planning document. The next implementation activity is local preparation and verification once the repository and operational requirements are confirmed.
