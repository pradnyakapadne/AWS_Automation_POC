# Cloud Custodian POC quick-start guide

**Audience:** AWS learners, support engineers and POC reviewers.  
**Scope:** the approved standalone AWS account in Mumbai (`ap-south-1`), Phase 1.

## What the POC does

Cloud Custodian is a policy-driven AWS resource scanner. This implementation runs it in Lambda, gathers EC2, EBS volume and Elastic IP information, evaluates YAML policies, and produces one HTML/JSON cost and ownership report. SES delivers the same consolidated report by email. The scanner can also write an owner tag when a separately approved mapping and exact resource permission are enabled.

You can use the retained deployed infrastructure for future approved runs. The daily scheduler is configured and disabled. Automatic owner tagging was successfully tested and then disabled. CI/CD is developed locally and awaits hosted and AWS verification. The POC was deployed using manual reviewed commands and Terraform. The test environment cleanup and current status are recorded in the [completion report](12_POC_Completion_Report.md).

## Read a report in five minutes

1. Open the local [synthetic HTML sample](../build/preview/report.html) in a browser, or open an authorized live report referenced by the [testing report](11_Exhaustive_Testing_Report.md).
2. Read the report date, time, account alias, scan status and source counts. `COMPLETE` means all three sources were collected successfully. `PARTIAL` or `FAILED` requires investigation.
3. Look at **Created today** and **Attention**. The first section uses evidence of resource creation and the IST calendar date. The second shows missing or invalid owners, running EC2, unattached EBS and unassociated EIPs.
4. Look at **All resources** and follow the related resource IDs to identify which disks or IPs belong to which EC2 instance.
5. Review the projected 24-hour cost. This is an estimate assuming the observed state continues. Resource usage and potential compute savings are separate numbers. A running instance is an attention flag; actual CPU activity is outside this POC.

| Example | Observation | Interpretation |
|---|---|---|
| EC2 stopped, EBS attached | Compute projection is $0 | Storage continues to incur charges |
| EBS available, zero attachments | Unattached-volume finding | Review the disk's purpose with its owner |
| EIP unassociated | Unused-IP finding | The allocation remains billable |
| Owner missing | Missing-owner finding | Identify a reliable creator and approved owner value |
| Owner tag applied | Final owner valid, original missing finding retained | The report records both the correction and its original finding |

## Try the offline example

From the project root on Windows, use the existing Python environment. For a fresh local environment, follow the prerequisites in the [implementation guide](07_Implementation_and_Testing_Guide.md).

```powershell
$env:AWS_EC2_METADATA_DISABLED = 'true'
.\.venv\Scripts\python.exe -m scripts.publish_policies validate
.\.venv\Scripts\python.exe -m scripts.preview
.\.venv\Scripts\python.exe -m pytest -q
```

The example tests use synthetic resource data. Open `build/preview/report.html` for the example report. The offline commands do not need an authenticated AWS account.

## Use the deployed POC after approval

1. Sign into the authorized standalone AWS account using the approved profile. Confirm the account ID and Mumbai region.
2. In Lambda, find `custodian-poc-scanner` and `custodian-poc-reporter`. The scanner image and reporter deployment are retained.
3. In Step Functions, find `custodian-poc-eod`. Review the existing completed executions and their reports before requesting a new one.
4. After approval for a single manual scan, submit a unique safe run ID, actual UTC observation time and `mode=manual`. The [operations guide](09_Operations_and_Policy_Management_Guide.md) provides the command and verification steps.
5. Follow the execution through scan and report. Consult the versioned evidence objects and SES delivery receipt. The authorized recipient can confirm email inbox receipt independently.

The configured scheduler runs at 17:30 IST daily when explicitly enabled. Schedule activation and automatic owner-tagging configuration each require approved changes and separate validation.

## Cost in simple terms

At the reviewed 21 December 2026 Mumbai public rates, a running Linux On-Demand t3.micro costs $0.26880 per day. An 8 GiB baseline gp3 volume costs $0.02432 per day, and an allocated standard public IPv4 costs $0.12000 per day. These amounts are before credits and taxes. The governance infrastructure has a separate estimated idle cost of $0.04–$0.06 over five days. Prior small manual scans were estimated around $0.0005–$0.0006 each. Actual AWS billing determines the charge.

## Where to go next

- [Architecture guide](08_Architecture_Guide.md) for the system flow, IAM boundaries and data model.
- [Implementation and testing guide](07_Implementation_and_Testing_Guide.md) for builders.
- [Operations and policy management guide](09_Operations_and_Policy_Management_Guide.md) for maintainers.
- [Glossary](10_Glossary.md) for AWS and Cloud Custodian terminology.
- [Exhaustive testing report](11_Exhaustive_Testing_Report.md) for verified outcomes and evidence.
