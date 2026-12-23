# Final Cloud Custodian POC implementation plan

**Implementation status update** — the approved functional POC, manual live tests, preventive tests and fixture cleanup have been completed. End-to-end CI/CD remains pending. The daily schedule and automatic owner tagging are disabled in the retained engine. See the [completion report and pending operational tasks](12_POC_Completion_Report.md#pending-operational-tasks) for their current disposition. The implementation sequence below records the original approved plan.

## Hard restriction — Phase 1 only

Use only the existing standalone AWS account. This restriction applies to design, implementation, deployment, testing and cleanup. It overrides conflicting instructions in all source documents. **There is no Phase 2.**

Do not create or join AWS Organizations, create organizational units (OUs) or member accounts, or design, implement, attach or test service control policies (SCPs). Exclude related API calls, permissions, Terraform modules, feature flags, examples, test cases and acceptance criteria. Reject any proposed change that introduces these dependencies or requires a second account.

**Recommended stopping point before AWS testing** — Complete steps 1–10 locally. This produces a reviewable implementation with no new AWS charges. Steps 11–13 describe a separately approved deployment of the governance infrastructure only. It can stay undeployed until the testing window is close.

## Scope and decisions

Use the approved standalone account in Mumbai (`ap-south-1`). Plan for one consolidated email at 17:30 Asia/Kolkata every day, weekends included. The report answers four questions for each resource. Who owns it? What state is it in? Does it need attention? What would another 24 hours in that state cost?

“Use” means observed state, attachment or association at scan time. A running machine may be busy. An attached disk may have no I/O. An associated address may carry no traffic. No CPU, traffic, idle-time, historical utilization or exact billing analysis is included.

The specification and roadmap describe a wider comparison with AWS Config. This plan covers Custodian independently. Leave any existing Config setup alone. Exclude test workloads, live scans including Custodian dry runs, email sends, schedule activation and tag changes. No RDS, EKS, NAT gateways, snapshots, load balancers or standalone network-interface governance.

**Policy management decision** — Maintain Cloud Custodian YAML files in Git and publish approved releases to private S3. The scanner downloads the active release at the beginning of each run. The ECR image contains the pinned Custodian runtime, Python application and dependencies. Routine policy changes within the supported resource types, permissions and reporting contract require an S3 publication only. This decision supersedes the original specification's instructions to bundle operational YAML policies inside the image.

## Target architecture

```mermaid
flowchart TD
    G["Local Git policy files"] --> V["Validate and publish approved policy release"]
    S["EventBridge Scheduler<br/>17:30 IST daily"] --> W["Step Functions"]
    W --> C["Cloud Custodian scanner Lambda"]
    E["Private ECR image<br/>Runtime and Python code"] --> C
    subgraph B["Private versioned S3 bucket"]
      A["Policies prefix<br/>Active manifest and release YAML"]
      I["Evidence prefix<br/>Inventory, scan manifest and reports"]
    end
    V --> A
    A -->|"Download active release"| C
    C --> R["EC2, EBS, Elastic IP inventory"]
    C --> T["CloudTrail management event history"]
    C --> O["Owner identification and conditional tagging"]
    O -->|"Scoped owner writes when enabled"| R
    C --> I
    W --> P["Reporting Lambda"]
    I --> P
    P --> I
    C -->|"Scanner lease"| D["DynamoDB lease and delivery tracking"]
    P --> D
    P --> M["SES consolidated email"]
    W --> L["CloudWatch monitoring"]
```

All deployed components operate in the approved standalone account. Terraform manages the infrastructure. A separate IAM provisioning role provides the Mumbai and owner-tag restrictions for resource creation. The schedule and owner-tag writes start disabled.

The updated editable [architecture diagram](01_Cloud_Custodian_Architecture.drawio) shows policy publication, the standalone account boundary and the daily execution path.

## S3 policy management

Use the existing POC bucket for versioned policy releases and scan evidence. The policy and evidence prefixes have separate permissions and retention settings.

```text
<poc-bucket>/
  <poc_id>/
    policies/
      active.json
      releases/
        <release_id>/
          ec2.yml
          ebs.yml
          eip.yml
    custodian/
      YYYY-MM-DD/
        <run_id>/
          manifest.json
          records.json
          report.html
          report.json
```

Each YAML file contains the inventory and relevant candidate policies for its resource type. Keep Git as the source of truth, with an authorized publishing script for release validation and upload.

| Policy file | Initial policies |
|---|---|
| `ec2.yml` | Complete EC2 inventory, missing or blank owner, running instances |
| `ebs.yml` | Complete EBS inventory, missing or blank owner, available unattached volumes |
| `eip.yml` | Complete Elastic IP inventory, missing or blank owner, unassociated addresses |

### Publish and activate a policy release

1. Edit the relevant YAML in Git and validate it locally against the deployed c7n version using `custodian validate` and the POC's policy checks.
2. Upload the complete approved release to a new release-specific S3 prefix. Record the Git revision, expected runtime version, policy names, each object's S3 version ID and SHA-256 checksum.
3. Publish `active.json` last. The manifest references the exact versions of all files in the validated release. The prior active version remains available through S3 Versioning for rollback. A failed publication before this step leaves the previous active release available.
4. At the beginning of each new scheduled or authorized manual run, download the active manifest once, then retrieve the referenced YAML versions to a run-specific temporary Lambda directory. Persist the selected release reference in run evidence before processing so retries of the same run use the same release.
5. Check file integrity, c7n compatibility, allowed resource types, unique policy names, pull mode, action-free policies and presence of the three mandatory unfiltered inventory policies. Execute only a valid complete release. If a file or manifest is unavailable or invalid, produce a FAILED or PARTIAL run with an explicit policy-loading error, suppress tag writes and report incomplete results.
6. Include the release ID, manifest version and policy versions in the scan manifest and report metadata. For an authorized rollback, republish the manifest of a previously approved complete release. The next new scan loads that release.

The scanner can read published policy objects and their versions. The authorized publisher can upload policies and activate a release through scoped IAM permissions. The scanner cannot modify policies or activate releases. Policy YAML performs detection only. The optional owner-tag action remains in the guarded scanner logic and retains its separate feature flag, owner mapping and resource-scope restrictions.

| Future change | Required release work |
|---|---|
| Adjust a filter or add a detection rule compatible with existing inventory and report fields | Validate and publish YAML to S3. The next scan picks up the approved release. |
| Add a new resource type outside the approved POC scope | Separately agree the scope change and implement appropriate IAM, inventory, normalization, reporting and pricing support. |
| Change application code or pinned Custodian dependencies | Build and publish a new ECR image, then update the engine Terraform deployment if the digest changes. |
| Change AWS permissions, scheduling or other infrastructure | Update the relevant Terraform configuration and review its plan. |

Terraform provisions the bucket, access permissions and scanner configuration. Subsequent policy releases use the publishing script, independently of Terraform apply and Docker builds.

## Cost decision before implementation

| Stage | What could be billed | Planning amount in USD |
|---|---|---|
| Write code, validate schemas, build images locally | No AWS account access needed. Assumes existing local tools and no paid CI runner. | **$0 incremental AWS cost** |
| Deploy and leave disabled | Private ECR storage, provisioned alarms, any retained logs, S3 state and artifacts, requests and deployment activity. | Example 0.3 GB of ECR storage costs $0.03/month. Adding the spec’s $0.15 small log/alarm allowance gives about $0.18/month before other usage. Illustrative only. |
| Later daily operation | Above costs plus Lambda duration and requests, orchestration, delivery, evidence and send tracking. | Spec §8 estimates **$0.28/month for 10 resources** or **$0.38 for 60**, including storage and monitoring. Do not add the disabled estimate again. |
| Later workloads | EC2 runtime, provisioned EBS and public IPv4. No such resources needed to implement the system. | Spec's workload-only examples are $16.58 and $96.38 for 30 days. These are outside the implementation budget. |

The spec uses US East reference prices and allowances. These figures are neither Mumbai quotes nor spending caps. They exclude taxes, data transfer, credits, labor and additional paid options. Existing workloads keep accruing their normal charges. One standard AWS-provided Elastic IP alone costs $0.005/hour, or $3.60 over 720 hours, even when unused. [AWS public IPv4 pricing](https://aws.amazon.com/vpc/pricing/)

The small operating estimate assumes 30 scans, 30 × 10 recipient deliveries, 150 workflow transitions, a 1 GB scanner running 60 seconds per scan and a 0.5 GB reporter running 10 seconds. The spec allocates roughly $0.15 for logs and an alarm, $0.03 for image storage, $0.03 for S3 and DynamoDB together, $0.03 for email and $0.036 for compute and orchestration. The SES assumption uses pay-as-you-go outbound pricing of $0.10/1,000 deliveries. Confirm the selected plan. [SES](https://aws.amazon.com/ses/pricing/) · [ECR](https://aws.amazon.com/ecr/pricing/) · [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/)

| Governance service | Small inventory (10 resources) | Larger inventory (60 resources) |
|---|---:|---:|
| Custodian scanner Lambda | $0.03000 | $0.06000 |
| Reporting Lambda | $0.00251 | $0.00501 |
| EventBridge Scheduler | $0.00003 | $0.00003 |
| Step Functions | $0.00375 | $0.00375 |
| SES (300 deliveries) | $0.03000 | $0.03000 |
| DynamoDB allowance | $0.01000 | $0.01000 |
| S3 allowance | $0.02000 | $0.04000 |
| CloudWatch allowance | $0.15000 | $0.20000 |
| ECR allowance | $0.03000 | $0.03000 |
| **Total estimated per month** | **$0.28** | **$0.38** |

Additional policy-management usage is expected to be very small. For 1 MB of retained policies and manifests, 120 downloads (three YAML files plus the manifest across 30 scans) and 20 uploads per month, the reference-rate estimate is approximately $0.00017/month for S3 storage and requests. Allow a small additional Lambda duration for download and validation. With an illustrative extra 1 second per 1 GB scan, this adds about $0.00050/month. The combined indicative increase is under $0.001/month at these assumptions, so the rounded $0.28 and $0.38 estimates remain appropriate. Actual storage, requests, versions, duration and Mumbai rates will be checked before deployment. [AWS S3 pricing](https://aws.amazon.com/s3/pricing/) · [AWS Lambda pricing](https://aws.amazon.com/lambda/pricing/)

**Implementation cost refinement (21 December 2026)** — The single deployed metric-math alarm observes both failed and timed-out workflow executions. Mumbai standard alarm metrics cost $0.10 each per month. Compared with the original one-metric allowance, the revised small and larger governance estimates are approximately $0.38 and $0.48/month, respectively. The [deployment approval sequence](03_Deployment_Approval_Sequence.md) provides five-day costs and separates each approval. No new AWS charges have been incurred during local implementation.

**Account and credits** — Keep the existing account plan unchanged. Before deployment, check service availability, remaining credits and expiration dates. If a component requires a paid upgrade, pause that component and document the limitation.

Cloud Custodian has no software license fee. Use the free 90-day CloudTrail management event history. Avoid a new trail, CloudTrail Lake, AWS Config, NAT, dedicated SES IPs, provisioned concurrency, enhanced paid image scanning and recurring Cost Explorer calls. [Custodian license](https://github.com/cloud-custodian/cloud-custodian/blob/main/LICENSE) · [CloudTrail FAQ](https://aws.amazon.com/cloudtrail/faqs/)

## Local implementation

### 1. Record boundaries and configuration

1. Create a configuration example with placeholders for account ID, account alias, region, unique `poc_id`, sender, private recipients, owner allowlist, principal mapping, approved exceptions and expiry, rate file, timeout and retention. Configure the policy bucket and active manifest key using common infrastructure outputs.
2. Default inventory capability on. Set `enable_schedule=false` and `enable_owner_tag_write=false`. Keep the identity map empty. No automatic invocation on deployment.
3. Define deployment and runtime checks that stop on an unexpected account or region. Use a single deployment profile for the approved account. Use temporary credentials. Never package credentials, recipient lists or personal mappings in Git or the container.

**Output** — A private configuration contract and documented defaults. No real account IDs or email addresses are required for local work.

### 2. Set up the repository and builds

1. Keep the existing documents. Add `src/scanner`, `src/reporter`, `src/shared`, `policies/ec2.yml`, `policies/ebs.yml`, `policies/eip.yml`, `rates`, `examples`, `scripts`, `infra/common` and `infra/engine`. Reserve fixture work for later.
2. Check the local prerequisites (Git, AWS CLI v2, Terraform, Python and Docker with Linux container support). Pin compatible Terraform, AWS provider, Python, c7n and Lambda base image versions after checking availability. Commit dependency hashes and provider locks. Supply PowerShell and shell build instructions.
3. Exclude local variables, credentials, state, saved plans, raw evidence and generated artifacts from version control. Protect any state backend separately from the expiring evidence prefix. Provide a PowerShell policy-publication script supporting versioned releases, manifest activation and rollback independently of the image build.

**Output** — Reproducible local builds with separate infrastructure states and no deployment credentials in CI.

### 3. Define the scan and evidence format

1. Derive the run ID from scheduled UTC occurrence, account, region and engine. Reserve explicit unique IDs and an observation timestamp for future manual runs. Derive the reporting date from Asia/Kolkata.
2. Use account + region + type + stable ID as the inventory key. Store name, observed time, state, owner and status, creator alias, creation time and evidence source, created-today flag, management source, relationships, findings, exceptions, tag decision and reason, completeness and cost fields.
3. Partition private S3 evidence by `poc_id/custodian/YYYY-MM-DD/run_id/`. Save the selected policy release reference, per-policy results, per-type JSON and canonical `records.json`. Write the final scan manifest last with policy versions, source counts, timestamps, errors and completion status. The reporter then writes `report.json` and `report.html` separately.
4. Pass only run identifiers and object references through Step Functions. Reject stale or mismatched inputs. Distinguish a successful empty result from a failed source.

**Output** — An agreed schema and synthetic example containing no real account data.

### 4. Implement one read-only Custodian scanner

Build one Lambda-compatible Linux container running pinned c7n in pull mode. Package the runtime and scanner code in the ECR image. Maintain the operational YAML in Git and publish it to S3 as described in the policy management section. At run time, fetch and validate the active policy release, then execute the files for the three supported resource types. Define three unfiltered inventory policies and separate action-free candidate policies. Reuse inventory where practical. Candidate results annotate inventory rows, with the matching policy names available in the report, and never create additional billable rows.

| Resource | Stable identifier | Capture and classify |
|---|---|---|
| EC2 | InstanceId | Include all non-terminated states. Flag running at the daily cutoff. Show stopped instances and related volumes and addresses. Keep approved exceptions visible with expiry. |
| EBS | VolumeId | Capture type, GiB, state, performance settings and attachments. Flag available volumes only when attachment list is empty. Include root disks. |
| Elastic IP | AllocationId | Capture association ID, interface and instance. Flag unassociated allocations. Resolve uncertain links using interface details and mark inconsistent observations for review. |

Use paginated Describe calls where supported, bounded retries with jitter, per-run temporary directories, sanitized filenames and explicit failure status. Handle disappearing resources and transitional states without inventing a stable state. Keep the runner outside a VPC.

**Output** — One scanner image definition, three validated policy files, S3 policy retrieval and release validation logic, and a normalizer that preserves complete inventory.

### 5. Add creation history and owner decisions

1. Compute the IST midnight-to-next-midnight interval in UTC, ending lookups at observation time. Batch CloudTrail lookups by RunInstances, CreateVolume and AllocateAddress. Paginate and throttle. Bound older lookups to 90 days and cache confirmed creation facts separately from run evidence.
2. Match successful response IDs, including multi-instance launches. Use EBS CreateTime for age. Treat EC2 restart times and current attachments as insufficient creator evidence. Mark an unconfirmed EC2 or EIP date unknown. Never log raw events.
3. Inspect lowercase `owner` on all three types. Preserve separate reasons for missing, empty, whitespace, invalid, unapproved and unknown. Trim and normalize emails for comparison. Preserve every nonblank value, including invalid ones.
4. For missing or blank values, propose an email only for an exact, approved one-to-one creator or session issuer mapping. Skip shared or ambiguous identities, conflicts and missing evidence. Leave parent inheritance disabled unless separately approved.
5. Build the optional write path inside the runner. Require the feature flag, an approved `poc_id` resource tag, exact ID and valid mapping. Re-read immediately before a narrowly scoped Custodian tag action and verify afterward. Serialize all scanner runs using one conditional, expiry-bounded DynamoDB lease in the existing table; the account's quota of 10 supports unreserved concurrency. An overlapping invocation exits without scanning or sending a duplicate report. Record proposed, skipped, applied or error with reasons and original status. Read and write are separate calls, so a concurrent owner edit remains a risk.

**Output** — Reviewable ownership proposals. The initial role has no permission to write tags.

### 6. Implement the estimate calculator

Maintain an offline, dated Mumbai USD catalog keyed by region, operating system, purchase model, instance or volume type and unit. Obtain the applicable rates before deployment using the [AWS Pricing Calculator](https://calculator.aws/). Do not copy the specification's US East examples into the Mumbai catalog.

| Component | Hourly calculation |
|---|---|
| Running supported Linux On-Demand EC2 | Instance-type hourly rate. Stopped compute is zero. Keep associated storage and addresses separate. |
| gp3 EBS | Provisioned GiB × monthly GiB rate ÷ 720 under the spec convention. Disclose unpriced extra IOPS or throughput. |
| Standard allocated EIP | One hourly charge per allocation regardless of association. Exclude automatically assigned public IPv4 from this inventory and disclose the gap. |

Multiply by 24 assuming unchanged state. Sum once per stable ID, round for display and show the known subtotal plus unknown count. Unsupported pricing, including unsupported OS or purchase options, stays unknown. Show only potential compute savings from stopping. Disclose excluded taxes, credits, data transfer, snapshots and CPU surcharges.

**Output** — A projection with a rate date, calculation basis and clear limits for every row.

### 7. Build the consolidated report and delivery protection

1. Render escaped HTML and plain text with date, IST observation time, weekend marker, account alias, region, freshness, completion status and active policy release ID. Use the subject `[POC][Custodian] AWS EOD cost review YYYY-MM-DD IST` with a warning for incomplete scans.
2. Show summary counts, created today, attention items, complete inventory, unknown inputs and projected spend. Include IDs, names, owner status, relationships, tag decisions, flags and hourly/24-hour estimates. Keep unknown age separate from older resources.
3. Use a conditional DynamoDB run-ID claim before SES delivery. Record SENDING, then SENT with the message ID. Treat an uncertain send or stranded SENDING as requiring operator review. Suppress automatic resends after an uncertain attempt. Expire terminal records after 30 days.
4. Send only to the private, approved list. Keep addresses and tag values out of operational logs. Grant the reporter no resource mutation privileges.

**Output** — A local report preview from synthetic data and a delivery module with duplicate protection.

### 8. Define the common Terraform stack

1. Provision through code a private encrypted, versioning-enabled S3 bucket with public access blocked, separate policy and evidence prefixes, on-demand DynamoDB with TTL, 14-day log groups, reporting Lambda and scoped IAM roles. Scope the 30-day result expiry to the evidence prefix, including lifecycle handling for noncurrent evidence versions and expired delete markers. Preserve the active release and prior approved releases needed for rollback. Review unreferenced policy releases for authorized cleanup. Define SES identity setup with a reuse option for existing identities.
2. Place the private ECR repository in the common stack so it exists before the scanner image is pushed. Retain the deployed digest and expire superseded images under a reviewed lifecycle rule.
3. Restrict each role to its required prefixes, table operations, logs and verified sender. Define a separate scoped policy-publication permission for the approved operator. Permit scanner policy reads (including specified S3 object versions) and evidence writes. Permit the reporter only its required evidence operations. Keep deployment privileges separate. Export names, ARNs, prefixes, active manifest key, log groups and repository URL without personal values.

**Output** — An independent foundation that needs no test instances, disks or addresses.

### 9. Define the engine and workflow

1. Reference common outputs, the policy bucket/manifest key and the approved image digest. Give the scanner only necessary inventory, history, policy-read, evidence and logging access. Omit CreateTags by default. A future write policy may allow only the owner key on approved EC2, EBS and EIP resources with supported conditions.
2. Define Standard Step Functions to invoke scanner, then reporter. Add timeouts, capped retries and a failure branch for PARTIAL or FAILED notices. Preserve known costs. A missing source must never appear as zero findings. Add a workflow failure alarm for failures that prevent reporting.
3. Configure EventBridge Scheduler with `cron(30 17 * * ? *)`, `Asia/Kolkata`, flexible window off and state disabled. Target report delivery within five minutes for a small inventory. Do not create separate policy schedules or S3 delivery triggers.
4. Exclude stop, terminate, volume deletion, address release or disassociation and tag deletion from all runtime roles. No automatic cost remediation.

**Output** — An inactive workflow with a single path from collection to reporting.

### 10. Prepare IaC compatibility and local handoff

1. Document explicit create-time owner tags for instances, implicit root volumes, standalone volumes and addresses. Choose one provider-supported volume tagging method. Limit Terraform drift exceptions to externally managed owner fields. Replacements still need an owner at creation.
2. Define preventive controls using IAM only on a dedicated POC provisioning role. Limit EC2 instance, EBS volume and Elastic IP creation to Mumbai and require the owner tag where supported. Check resource-level authorization separately for instance, volume and address creation, including volumes created by RunInstances. Keep existing users, other roles and the scanner unaffected. Document that these controls cover only requests made through this role. Reserve live enforcement checks for the subsequent standalone-account testing plan.
3. Run local formatting, Terraform initialization with backend disabled and validation, c7n schema and policy validation, dependency review and packaging. Validate policy release manifests and the local loader against synthetic files, including missing or invalid releases. Check the code and Terraform plans against the standalone restriction before deployment. Inspect IAM definitions and the synthetic report. No authenticated inventory calls or AWS dry runs.
4. Deliver a README with prerequisites, private configuration instructions, build order, expected outputs, permissions, cost assumptions, deployment gates, independent S3 policy publication and operator-controlled rollback. Keep live test procedures separate.

**Local completion milestone** — Code and infrastructure definitions are reviewable and packaged. No deployment, verified delivery or detection accuracy is claimed.

## Optional deployment after explicit approval

### 11. Confirm the standalone account and budget

Confirm the standalone account ID, Mumbai region and temporary credentials before any plan against AWS. Review current spend, credits and existing controls. Arrange $1 and $5 budget notifications with approval. Alerts do not cap charges. Confirm the SES sender and private recipient list.

### 12. Deploy common infrastructure, then publish the image and initial policies

Produce a saved common Terraform plan, review every proposed change and cost, and obtain explicit approval before applying that plan. Reject unrelated changes. Complete sender and recipient verification in Mumbai for SES sandbox delivery, accounting for AWS verification emails. Publish the reviewed runtime image to the approved ECR repository and record the immutable digest. Use the authorized policy-publishing script to upload the three validated YAML files, record their versions and activate the first release in the provisioned S3 policy prefix. Record the active manifest and release identifier for the deployment handoff. [SES sandbox requirements](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html)

When sender and recipient addresses are pending, the common stack supports deployment with email delivery disabled, empty email inputs, zero SES identities and no SES send permission. Confirm addresses and obtain separate approval for identity verification and enabling email delivery.

### 13. Deploy the disabled engine and stop

Generate a separate engine plan with the image digest and the S3 policy manifest location. Confirm the account, region, scoped permissions, initial policy release and disabled settings. Apply only after review and approval. Record Terraform outputs, image digest, active policy release, workflow ARN, log groups, retention and estimated ongoing charges. Leave the schedule and tag writes disabled. Do not invoke the workflow.

If testing is delayed, review the cost of holding infrastructure. For approved rollback, disable triggers, preserve authorized evidence, review the engine removal plan before the common stack and remove only POC-owned artifacts. Preserve shared storage and all pre-existing account resources.

## Implementation completion checklist

| Milestone | Evidence required |
|---|---|
| Local project ready (steps 1–2) | Configuration example, reproducible dependency locks, build commands and standalone account boundary |
| Scanner ready (steps 3–5) | Validated inventory policies, policy loader and release checks, normalized data contract, creation history handling and guarded owner-tagging logic |
| Reporter ready (steps 6–7) | Dated pricing catalog, synthetic HTML/JSON preview and duplicate delivery protection |
| Infrastructure ready (steps 8–10) | Common and engine Terraform definitions, versioned S3 policy and evidence configuration, publishing and rollback script, scoped IAM, disabled defaults, local validation and implementation README |
| Optional infrastructure deployment complete (steps 11–13) | Approved Terraform plans and outputs, approved image digest and active S3 policy release, cost estimate and inactive workflow |

Complete the implementation review at the local milestone. Deploy the governance components when authorized and practical. Live inventory and resource testing, owner-tag writes, IAM enforcement checks, delivery verification and schedule activation belong to a separately agreed standalone-account testing plan.

## Source guide

- [Specification](01_Cloud_Custodian_Codex_Specification.md) §§1–4 and 7 provide the applicable scanner, reporting and infrastructure design. The IaC tagging guidance in §5 and cost estimates in §8 apply within the standalone scope.
- [Implementation and testing guide](01_Cloud_Custodian_Implementation_and_Testing_Guide.docx) provides the applicable local setup and deployment guidance. Live exercises are deferred.
- [Roadmap](01_Cloud_Custodian_Roadmap.docx) and [proposal](01_Cloud_Custodian_Proposal.docx) provide original background. The roadmap's 3–5 sessions cover a broader POC including testing.
- [Updated architecture diagram](01_Cloud_Custodian_Architecture.drawio) reflects the standalone scope and approved S3 policy management design in this plan.
