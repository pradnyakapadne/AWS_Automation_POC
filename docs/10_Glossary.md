# Cloud Custodian POC glossary

**Audience:** developers, cloud learners, business stakeholders and new operators.

| Term | Meaning in this POC |
|---|---|
| AWS account | The boundary containing AWS resources, identities and billing. This POC uses a single approved standalone account. |
| Region | An AWS geographic area. The approved region is Mumbai (`ap-south-1`). |
| Availability Zone (AZ) | A separate location inside a region. EC2 and an attached EBS volume must use the same AZ. |
| ARN | Amazon Resource Name, an identifier for a resource or IAM identity, including account and region where applicable. |
| AWS CLI profile | The named local authentication configuration used by the AWS CLI and SDK. |
| AWS credit | Promotional balance that may offset eligible AWS charges. Billing estimates are before credits. |
| POC | Proof of concept, a controlled demonstration of technical feasibility. |
| Fixture | A deliberately created temporary resource used to prove expected behavior in a controlled test. |
| Cloud Custodian (c7n) | A policy engine that discovers and evaluates cloud resources using YAML policies. |
| CI (Continuous Integration) | Automated validation, testing and building of proposed code changes. The POC includes local checks and a validation-only workflow file. |
| CD (Continuous Delivery/Deployment) | A controlled process for publishing validated artifacts and deploying reviewed releases. The POC's manual deployment succeeded, and the automated release workflows are developed locally with hosted and AWS verification pending. |
| OIDC (OpenID Connect) | GitHub's temporary identity token lets AWS issue short-lived credentials for a specific approved workflow environment. |
| Remote Terraform state | A private shared state file in S3 that tells Terraform which resources it already manages and supports a lock during updates. |
| Policy YAML | Human-readable definition of a resource type, name and conditions used by Custodian. |
| Pull mode | Scan existing resource inventory when invoked. |
| Inventory rule | An unfiltered rule returning the complete observed inventory of a resource type. |
| Candidate filter | A detection rule selecting resources with a specific finding, such as missing owner or unassociated IP. |
| Resource finding | An observation that deserves attention, recorded in the report. |
| `owner` tag | Lowercase metadata key holding an approved email identifying a resource owner. |
| `poc_id` tag | Resource tag used to establish the approved POC write scope. |
| Creation provenance | Reliable creation event, timestamp and principal information establishing how a resource was created. |
| Identity map | An explicit mapping from a trusted IAM or STS principal ARN to an approved owner email. |
| Allowlist | The explicitly approved owner email values. |
| EC2 | AWS virtual machine service; instance state indicates whether the instance is running or stopped. |
| EBS | Persistent block storage used as EC2 disks. Attached and unattached volumes incur provisioned storage costs. |
| Root EBS volume | The instance's boot disk. The fixture root volume was configured to be deleted on instance termination. |
| gp3 | General Purpose SSD EBS storage type; priced by capacity and, where applicable, extra provisioned performance. |
| Elastic IP (EIP) | An allocated public IPv4 address in AWS, which may be associated or unassociated. |
| ENI | Elastic Network Interface. An EC2 instance receives a primary interface linking it to the network. |
| Security group | A virtual firewall controlling permitted network traffic. The fixture group had zero ingress and egress rules. |
| VPC | Virtual Private Cloud, an isolated logical AWS network. The fixtures used an existing VPC and subnet. |
| AMI | Amazon Machine Image, an image definition used to launch an EC2 instance. |
| Lambda | AWS serverless compute service. The POC has a scanner and reporter function. |
| ECR | Elastic Container Registry, the private repository for the scanner's runtime image. |
| Image digest | Immutable SHA-256 reference to the exact container image used by Lambda. |
| S3 | AWS object storage used for policies, manifests, scan data and reports. |
| Version ID | S3-assigned identifier for a stored object version. |
| Policy release | Set of versioned YAML files and their manifest considered as one reviewed unit. |
| Active manifest | S3 JSON object referencing the approved active release and its exact object versions and checksums. |
| SHA-256 | Cryptographic digest used to check artifact integrity. |
| CloudTrail | AWS API event history service, used for resource creation evidence and tagging audit events. |
| IAM | Identity and Access Management. Controls AWS actions, resources, identities and conditions. |
| STS | Security Token Service. Used to get caller identity and obtain temporary assumed-role credentials. |
| IAM role | Identity with a trust policy and permissions policy, assumed by an approved principal or service. |
| Inline policy | IAM permission document attached to a specific role; used for scoped scanner and provisioner permissions. |
| Explicit deny | IAM policy decision that takes precedence over an allow when its conditions match. |
| Preventive control | A permission condition that rejects a requested creation operation before resources are created. |
| Dry run | EC2 authorization-only API check with `DryRun=true`; `DryRunOperation` indicates permission and `UnauthorizedOperation` indicates denial. |
| IAM policy simulator | Evaluates permission decisions with supplied action, resource and context values without performing the simulated operation. |
| Step Functions | AWS orchestration service; the state machine calls scanner then reporter. |
| EventBridge Scheduler | Service that triggers a workflow on a configured schedule and timezone when enabled. |
| Run ID | Unique identity for a report workflow and its evidence objects. |
| DynamoDB | AWS NoSQL database used for scanner and delivery coordination. |
| Conditional write | DynamoDB operation allowed only when a record satisfies its condition, preventing overlapping claims. |
| Scanner lease | A short-lived conditional lock representing the currently executing scanner. |
| Idempotency | Designing operations to keep results consistent when a request is retried; delivery claim prevents duplicate sends for a run. |
| TTL | Time-to-live, a timestamp used for expiry of DynamoDB records. |
| SES | Simple Email Service, sends the consolidated POC report to a verified address. |
| SES sandbox | Restricted sending environment that uses verified recipients, subject to service limits. |
| SES message ID | The service identifier returned for an accepted send request. |
| CloudWatch | AWS metrics, logs and alarm service, used for workflow, Lambda and email delivery observations. |
| Terraform | Infrastructure-as-code tool used to define, plan and manage AWS resources. |
| Terraform state | Private record of managed infrastructure and resource IDs. There are independent common, engine and fixture states. |
| Terraform plan | Read-only proposed state-change description for review; a saved plan can be applied after approval. |
| Terraform apply | Executes an approved planned configuration change. |
| Terraform destroy plan | A reviewed plan proposing deletion of managed resources in an explicitly selected stack. |
| Drift | Difference between observed resource configuration and prior Terraform state/configuration. |
| `ignore_changes` | Terraform lifecycle setting preserving an authorized external change to selected fields, such as owner tags. |
| No-op | A plan entry requiring no change. |
| Replacement | Terraform would delete and recreate a resource due to a change that cannot be updated in place. |
| Cost projection | Estimated spend over 24 hours at current observed state and reviewed regional rates, excluding actual discounts or credits. |
| Baseline gp3 | Included volume performance used in the POC test, 3,000 IOPS and 125 MiB/s. |
| Scan status | `COMPLETE`, `PARTIAL` or `FAILED` indicates completeness of scan sources and evidence. |
| Read-only owner mode | Inventory and reporting occur with the application write flag disabled and no tag-write permission. |
| Audit evidence | Private versioned reports, policy selections, AWS metadata, logs, plan reviews and CloudTrail event records used to verify specific test results. |

See the [quick-start guide](06_Quick_Start_Guide.md) and [architecture guide](08_Architecture_Guide.md) for these concepts in context.
