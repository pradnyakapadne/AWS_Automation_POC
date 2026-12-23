# Proposed first live test — read-only manual workflow

The common stack and Cloud Custodian engine have been deployed and configuration-verified. The daily schedule is disabled, the owner-write flag is false, and the scanner role lacks CreateTags. This document requests a separate approval for a single live invocation.

## Exact proposed actions

1. Confirm the default profile points to the approved Mumbai account and the schedule and owner-write flags remain disabled.
2. Start the Standard Step Functions workflow custodian-poc-eod once, using a unique manual run ID and a timezone-aware observation timestamp.
3. Observe the execution to completion. The scanner should acquire its existing DynamoDB lease, load the active S3 policy manifest, read existing EC2/EBS/Elastic IP inventory and relevant CloudTrail creation history, and write private S3 evidence.
4. The reporter should read that run's evidence, calculate projected costs, generate HTML and JSON, claim the delivery lock and send one consolidated POC email to the approved verified SES address.
5. Check execution status, S3 manifest and report completeness, policy versions, delivery status and sanitized log messages. If any source fails, report the failure or partial result explicitly. Investigate any required fix and request further approval before rerunning the live workflow.

The test reads existing resources in the approved account. It creates no EC2 instances, volumes, Elastic IPs, network resources or new AWS infrastructure. Owner-tag writes and the daily schedule stay disabled. There are no stop, terminate, delete or release actions. Logs and report evidence use the configured 14-day and 30-day lifecycles.

The manual execution records the actual observation time and is labeled manual in the email. It is a real read-only discovery and delivery test, not a scheduled 17:30 run or a test of historical resource state.

## Estimated additional five-day cost

| Item | One scan/delivery, illustrative upper runtimes |
|---|---:|
| Scanner Lambda at 1 GB for up to 210 seconds | $0.00350 |
| Reporter Lambda at 0.5 GB for up to 45 seconds | $0.000375 |
| Standard Step Functions and Lambda requests | Approximately $0.0002 |
| Single recipient SES email | $0.0001 |
| S3 result storage and requests, DynamoDB lease and delivery tracking | Less than $0.001 for a small inventory |
| CloudWatch logs, up to 5 MB example | Approximately $0.00335 plus negligible five-day storage |
| **Indicative incremental total** | **Under $0.01** before credits for the small-inventory example |

The inactive infrastructure continues at the already estimated $0.04–$0.06 per five days. Actual first-run duration, inventory size, logging and service usage determine its cost. This estimate is not a cap. Any additional run or fixture provisioning requires its own approval.

## Approval required

No live invocation has been started. Ask the user to approve the single manual read-only workflow and one SES email before executing it.
