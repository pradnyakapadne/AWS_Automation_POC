# Deployment approvals and five-day estimates

## Account boundary and current status

The POC uses the existing standalone AWS account in Mumbai. The account plan, credits and existing resources are protected. Each AWS change or live test requires explicit approval after presenting its scope, cost and effects. Local compilation, synthetic tests and anonymous public pricing research are complete without account usage.

Before preparing the first real Terraform plan, confirm the approved account ID, temporary CLI profile or login, exact operator IAM principal, account plan/service availability and remaining credits. The approved operator also checks current spend and Lambda concurrency quota. SES addresses can be confirmed separately. The initial stack keeps email delivery disabled, creates zero SES identities and grants no SES send permission until the corresponding change is separately approved. Account-level budget alerts are a separate optional approved change. No credit or plan changes are included.

## Five-day costs before credits and taxes

These are incremental illustrative estimates in USD for the listed POC components during five days (120 hours); existing workloads and usage continue to be billed separately. S3 and ECR assume same-region access. The public AWS rate data was checked on 21 December 2026. Monitor actual billing and keep the hold period short.

| Item | Quantity and rate | Five-day estimate |
|---|---|---:|
| S3 Standard policy/result storage | 10 MB, $0.025/GB-month × 5/30 | $0.00004 |
| S3 requests | 100 PUT at $0.005/1,000 and 100 GET at $0.0004/1,000 | $0.00054 |
| ECR | Allow 0.3 GB, $0.10/GB-month × 5/30 | $0.00500 |
| CloudWatch metric math alarm | Two standard alarm metrics at $0.10/metric-month × 5/30 | $0.03333 |
| CloudWatch logs | Illustrative 10 MB ingestion at $0.67/GB, retained under the 14-day lifecycle | $0.00670 plus small storage |
| Scanner Lambda | Five 60-second runs at 1 GB × $0.0000166667/GB-second | $0.00500 |
| Reporting Lambda | Five 10-second runs at 0.5 GB × $0.0000166667/GB-second | $0.00042 |
| Lambda requests | Ten invocations × $0.0000002 | $0.000002 |
| Step Functions | Approximately 25 standard transitions at reference $0.025/1,000 | $0.00063 |
| Scheduler | Five invocations at reference $1/million | $0.000005 |
| SES | 50 recipient deliveries at pay-as-you-go $0.10/1,000 | $0.00500 |
| DynamoDB | Small on-demand delivery records and requests | $0.002 allowance |
| IAM, CloudTrail Event History | IAM roles/policies and ordinary Event History lookups | $0.00 |
| **Illustrative five days of daily governance operation** | Above small-volume assumptions | **About $0.06** |

The implemented CloudWatch alarm observes both failed and timed-out Step Functions executions. AWS prices a metric-math alarm by the underlying metrics. This increases the original specification's one-metric planning allowance by about $0.10/month before free usage. The revised comparable operating estimate is approximately $0.38/month for the smaller case and $0.48/month for the larger case, using the original assumptions for all other services.

The Mumbai Lambda quota is 10, so the scanner uses the existing DynamoDB table to acquire and release one conditional lease per scan. No additional table or quota increase is required. Five scans typically add ten small DynamoDB write requests and negligible cost within the allowance above.

Public price evidence:

- [Mumbai CloudWatch price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/current/ap-south-1/index.json)
- [Mumbai Lambda price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSLambda/current/ap-south-1/index.json)
- [Mumbai ECR price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECR/current/ap-south-1/index.json)
- [Published S3 rates](https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/s3/USD/current/s3-standard.json)
- [AWS Step Functions pricing](https://aws.amazon.com/step-functions/pricing/), [EventBridge pricing](https://aws.amazon.com/eventbridge/pricing/), [SES pricing](https://aws.amazon.com/ses/pricing/).

## Approval sequence

| Separate approval | Proposed activity | Five-day cost impact |
|---|---|---:|
| 1. Common stack | Create one private, versioned encrypted S3 bucket, one empty private ECR repository, on-demand DynamoDB, reporter Lambda and log group, and scoped reporter/publisher/provisioner IAM roles. SES delivery and identity creation stay disabled pending email confirmation. No Lambda invocations. | **$0 to $0.01** under idle/metadata assumptions |
| 2. Image publication | Publish the reviewed local scanner container to the approved private repository using a unique immutable tag. Record the ECR digest. | **About $0.005** for 0.3 GB held five days |
| 3. Initial policy release | Upload the three validated policy files and active manifest using the publisher role. Retain earlier versions for rollback. | **Less than $0.001** |
| 4. Engine stack | Create scanner Lambda, scoped roles, one Standard Step Functions state machine, disabled schedule and failure alarm. No scans or owner writes. | **About $0.034** for the alarm; small additional metadata usage |
| 5. Read-only live workflow | Execute one unique scan and deliver one approved test report. Report evidence and verify account state without provisioning fixture resources. | **Typically under $0.01** incremental at small scan size |
| 6. Fixture creation and testing | Agree quantities, instance type, run duration, storage and public IPv4 individually before provisioning. | Calculate from the actual quantities and 120-hour maximum hold scenario |
| 7. Owner/IAM enforcement or schedule activation | Review applicable IAM and tag writes, exact targets, expected mail and daily run count. Apply only the specifically approved change. | Based on the additional invocations and resource hold time |
| 8. Cleanup | Review exact POC-owned artifacts, states, logs, image/policy versions and fixture resources to remove. Stop recurrence first. | Estimate remaining storage/evidence retention and check delayed billing |

Five days with the common, image, policies and disabled engine deployed together are expected to cost roughly **$0.04–$0.06** before credits, depending on retained artifacts and usage. Five days of active governance reports add small request, compute and delivery charges. A conservative operational allowance is **$0.10** for five days at the initial inventory size; a scan near its timeout or substantially larger logs could raise costs.

Target resource testing is a separate approval. Public Mumbai reference rates confirmed in the AWS catalog are $0.0112/h for Linux shared On-Demand t3.micro, $0.0912/GiB-month for standard gp3 capacity and $0.005/h per standard allocated public IPv4. For five days at their maximum hold time a single running t3.micro costs $1.344, an 8 GiB gp3 volume costs about $0.122, and each allocated EIP costs $0.60. Any fixture proposal will specify the actual quantity, runtime, cleanup and projected combined total before approval.

## First deployment preparation

For the first common-stack plan, obtain the actual account ID, approved temporary CLI profile and exact operator principal ARN. Produce a redacted Terraform plan with SES delivery disabled and list exact resources and IAM scope for approval. After the sender and recipients are confirmed, review the separate email configuration plan. If a nominated address requires verification, explicitly include the verification email in that approval. Inventory and live email tests remain disabled.
