# Cloud Custodian Phase 1 architecture guide

**Audience:** solution architects, cloud engineers and technical reviewers.

## Scope and design decisions

The solution operates in one approved existing AWS account in `ap-south-1`. The three governed resource types are EC2 instances, EBS volumes and allocated Elastic IPs. The scanner inventories the regional resources, evaluates ownership and usage findings, and projects the next 24 hours of cost. The report groups resource creation today in Asia/Kolkata and identifies relationships. Usage is the observed lifecycle state, attachment or association, with no requirement for workload agents.

The hard standalone restriction applies across deployment, runtime and testing. All infrastructure is provisioned with separate Terraform states. Policy definitions live in local YAML and are published as versioned S3 releases. The runtime image is pinned by digest and carries the Custodian execution engine and Python application. The schedule is configured and currently disabled; owner-tag writes were successfully demonstrated and subsequently disabled. The code and artifacts were validated locally and published and deployed with approved manual commands. CI/CD workflows and the private remote-state bootstrap are developed locally. Hosted and AWS release verification remain pending (see [CI/CD guide](14_CICD_Local_Implementation_Guide.md)).

## Component diagram

```mermaid
flowchart LR
    Dev[Approved local YAML] --> Pub[Scoped publisher role]
    Pub -->|Versioned YAML and active manifest| S3[(Private S3 storage)]
    ECR[Immutable ECR scanner image] --> Scan[Scanner Lambda]
    Trigger[Approved manual run or enabled Scheduler] --> SF[Standard Step Functions]
    SF --> Scan
    Scan -->|Acquire scanner lease| DDB[(DynamoDB)]
    S3 -->|Load exact approved policy versions| Scan
    Scan -->|Describe resources| EC2[EC2, EBS and Elastic IP]
    Scan -->|Read creation events| CT[CloudTrail event history]
    Scan -->|Conditional approved owner write| EC2
    Scan -->|Manifest and records| S3
    Scan --> SF
    SF --> Report[Reporter Lambda]
    S3 --> Report
    Report -->|Delivery claim| DDB
    Report -->|HTML, JSON, delivery payload| S3
    Report -->|One consolidated email| SES[SES verified recipient]
    SF --> CW[CloudWatch logs and alarm]
```

The editable [architecture drawing](01_Cloud_Custodian_Architecture.drawio) captures the original design. The following describes the implemented runtime.

## Infrastructure and ownership of each component

| Component | Terraform stack | Purpose |
|---|---|---|
| S3 | `infra/common` | Encrypted, private, versioned policy and evidence storage; scoped prefixes |
| ECR | Common | Private immutable-tag scanner repository; Lambda runtime image |
| DynamoDB | Common | On-demand conditional scanner lease and one delivery claim per run; TTL |
| Reporter Lambda | Common | Python package, 512 MB, 45-second timeout, renders and delivers report |
| SES | Common configuration | Verified Mumbai sender and recipient; existing identity reused |
| Scanner Lambda | `infra/engine` | Linux/AMD64 image with Custodian 0.9.53, 1 GB, 210-second timeout |
| Step Functions | Engine | Standard sequential scan and report workflow, bounded retry and failure paths, 300-second overall timeout |
| EventBridge Scheduler | Engine | Daily cron at 17:30 Asia/Kolkata, including weekends; configured disabled |
| CloudWatch | Common and engine | Lambda logs with 14-day retention; workflow failure/timeout metric alarm |
| IAM | Common and engine | Separate runtime, workflow, scheduler, publisher and dedicated provisioning roles |
| Test fixtures | `infra/fixtures` | Independently managed temporary EC2, disks, IP and isolated group for controlled testing |

The three Terraform stacks have independent state and approval boundaries. Common outputs are passed into the engine variables. The fixture stack reuses the existing default VPC and subnet with its own security group. The governance engine needs no running test VM, NAT gateway or workload network component.

## Execution sequence

```mermaid
sequenceDiagram
    participant W as Step Functions
    participant S as Scanner
    participant D as DynamoDB
    participant B as S3
    participant A as AWS APIs
    participant R as Reporter
    participant E as SES
    W->>S: Manual or scheduled scan event
    S->>D: Conditional lease
    alt Lease busy
        S-->>W: BUSY; workflow completes without report
    else Lease acquired
        S->>B: Select and pin manifest and versions
        S->>A: Inventory and creation history
        opt Approved owner writes enabled and fully scoped
            S->>A: Re-read, apply owner, read back
        end
        S->>B: Store canonical records and manifest
        S->>D: Release lease
        S-->>W: Run identity and scan status
        W->>R: Generate report
        R->>B: Retrieve same-run evidence
        R->>B: Freeze delivery payload and publish reports
        R->>D: Conditional delivery claim
        R->>E: One SES send attempt
        R->>D: Record delivery status and message ID
        R-->>W: Complete or incomplete outcome
    end
```

The scanner uses a 300-second DynamoDB lease with a conditional acquisition and conditional release. This addresses the account's small Lambda concurrency quota without reserving all concurrency. A unique `run_id` defines a single immutable manual scan. A scheduled run derives its ID from schedule time, account, region and workflow name. The reporter has a separate durable delivery claim, tracks ambiguous sends and avoids retrying a possibly delivered message.

## Policy release design

| YAML | Inventory rule | Candidate findings |
|---|---|---|
| `policies/ec2.yml` | `ec2-inventory` | `ec2-owner-missing`, `ec2-running` |
| `policies/ebs.yml` | `ebs-inventory` | `ebs-owner-missing`, `ebs-unattached` |
| `policies/eip.yml` | `eip-inventory` | `eip-owner-missing`, `eip-unassociated` |

All nine published rules are action-free pull-mode rules. The scanner reads one consistent inventory per resource type and evaluates candidate filters against that snapshot. The publisher writes unique release objects, verifies each stored version and SHA-256 digest, then activates `active.json`. The scanner records the selected manifest version and policy references before processing; retries use the pinned selection. Invalid release, partial inventory or uncertain identity history is reported, and writes are suppressed when scan errors are present.

```text
<poc-id>/policies/active.json
<poc-id>/policies/releases/<release-id>/ec2.yml
<poc-id>/policies/releases/<release-id>/ebs.yml
<poc-id>/policies/releases/<release-id>/eip.yml
<poc-id>/history/creation.json
<poc-id>/custodian/<YYYY-MM-DD IST>/<run-id>/
  policy-selection.json
  ec2.json, ebs.json, eip.json
  policies/<policy-name>/resources.json
  records.json, manifest.json
  report.json, report.html, delivery-payload.json
```

Evidence has a 30-day lifecycle including noncurrent versions (the policy and creation-history keys have their own scope). Keep required evidence in approved private storage before expiry. The normal policy update path changes a supported YAML release in S3. A new resource type also requires review of runtime support, permissions, record schema, pricing and Terraform as applicable. See the [operations guide](09_Operations_and_Policy_Management_Guide.md).

## Resource, ownership and cost semantics

| Data | Implementation |
|---|---|
| Inventory identity | Account, region, resource kind, ID |
| EC2 state | EC2 lifecycle state; running yields an attention finding, stopped yields zero future compute estimate |
| EBS usage | State and attachments; `available` plus zero attachments is unattached |
| EIP usage | Association/ENI/instance relationships; unassociated allocation is a finding |
| Creation time | EBS native creation time, successful matching CloudTrail EC2/EIP creation events, bounded history cache |
| Owner tag | Lowercase `owner`; distinctions for absent, empty, whitespace, invalid or disallowed email; existing nonblank values preserved |
| Tag proposal | Exact trusted creator principal mapped to an approved email address; unknown or conflicting provenance produces no proposal |
| Findings | Original policy/canonical findings retained even if an approved write resolves an owner tag |
| Pricing | Reviewed offline USD Mumbai list-rate catalog, dated rate inputs, hourly and projected 24-hour costs |

The reporter sums each resource once. Compute projection is supported for running, shared-tenancy, Linux On-Demand instances with a known rate and zero for stopped instances. Supported gp3 storage includes provisioned capacity and known performance charges above included baseline. Standard AWS-provided allocated IPv4 pricing applies regardless of association. The UI shows unknown or incomplete pricing explicitly rather than counting missing data as zero. It excludes actual utilization, discounts, taxes, credits, transfer, snapshots, CPU credit surcharges and unsupported price models.

## IAM boundaries and security

| Role | Scope of permission |
|---|---|
| Scanner | EC2 describe, CloudTrail lookup, approved S3 policy read/evidence write, log operations, bounded DynamoDB lease |
| Reporter | Current-run evidence read/report write, existing delivery claim, scoped SES send, logs |
| Step Functions | Invoke the two approved Lambda functions |
| Scheduler | Start the approved state machine only |
| Policy publisher | Write and verify approved policy releases and active manifest using separate temporary credentials |
| Provisioner | Create EC2/EBS/EIP requests in Mumbai with required nonempty owner request tags, and create-time tag permissions |

The scanner begins in read-only ownership mode. For an approved tagging demonstration, Terraform adds only the `ec2:CreateTags` action on exact approved resource ARNs, required POC identifier, lowercase key and approved value. The absent-only demonstration additionally rejects tagging resources that already have an owner. The application re-reads the resource and verifies the result. The Lambda mapping and allowlist are private variables; credentials, sensitive state and plans belong in local private storage. The temporary write policy was removed after the demonstration.

The runtime roles exclude stop, termination, disk deletion, IP release/disassociation and tag deletion privileges. Operational cleanup uses the operator and an exact reviewed fixture plan.

## Observability and failure cases

- `COMPLETE` means successful sources; partial or failed coverage is labeled and triggers the failure path.
- Unknown creator or age stays unknown; the CloudTrail lookup uses a bounded time/page budget and records errors.
- A duplicate scanner lease skips the overlap. Expiry bounds a stuck scanner lease.
- A delivered SES message is corroborated by private delivery state and CloudWatch metrics. The recipient confirms inbox placement.
- CloudWatch retains Lambda logs for 14 days. The workflow alarm covers failed or timed-out executions.

See the [implementation and testing guide](07_Implementation_and_Testing_Guide.md) and [testing report](11_Exhaustive_Testing_Report.md) for the verified practical results and deferred scheduled operation.
