# Targeted standalone-account POC fixture and testing plan

## Objective

The first approved live read-only report verified one existing stopped EC2 instance and one attached EBS volume, both without owner tags. Elastic IP discovery succeeded with zero results. The next proposed fixture group covers running compute, a removable standalone disk and an unused allocated public IP. Existing resources remain outside the fixture state and will be treated as read-only inventory.

Use the same approved Mumbai account, governance infrastructure, three S3 policy files and daily report configuration. Scheduling and automatic owner writes remain disabled until a separate approved change. All creation, attachment/state changes, workflow invocations, tag-write enablement and cleanup require independent approval.

## Proposed fixtures

| Resource | Configuration | Expected initial finding |
|---|---|---|
| EC2 | One Linux t3.micro, x86_64, On-Demand shared tenancy, standard CPU credits, no public IPv4 and no SSH | Running compute; valid create-time owner |
| Root EBS | One 8 GiB encrypted gp3, 3,000 IOPS and 125 MiB/s, delete on authorized instance termination | In use; valid owner explicitly supplied through volume_tags |
| Standalone EBS | One 8 GiB encrypted gp3, same AZ, baseline performance, left unattached | Unattached; owner intentionally omitted |
| Elastic IP | One Amazon-provided VPC IPv4 allocation, initially unassociated | Unassociated; owner intentionally omitted |
| Security group | One fixture-specific group in the existing default VPC, zero ingress and egress rules | No inbound access or outbound network traffic |

Use the existing default VPC/subnet in ap-south-1a. The read-only planning checks confirmed an available Amazon Linux 2023 x86_64 AMI (8 GiB root snapshot), t3.micro offered in the selected AZ, no fixture-name/tag conflicts, 8 standard On-Demand vCPUs and 5 Elastic IPs quota, and an AWS-managed default EBS encryption key. Explicitly disable public IPv4 on the instance even though the default subnet enables it. No VPC, subnet, internet gateway, NAT gateway, new IAM identity, SSH key, instance profile, snapshot or load balancer is planned. The instance's implicit private network interface is part of EC2 creation.

All fixtures carry `poc_id=custodian-poc`, `fixture_id=fixture-01` and `managed_by=terraform`. Use the previously confirmed email as the proposed valid owner for EC2 and its root volume, subject to approval of the exact create plan. This is an explicit create-time fixture tag and does not approve a CloudTrail identity mapping or automated owner writes. The unattached volume and Elastic IP deliberately omit owner so their findings can be reviewed. The dedicated owner-enforcement provisioning role is not used for the initial missing-tag fixtures.

The fixture Terraform stack has independent state in `infra/fixtures`. The four managed AWS resource definitions include the instance, standalone volume, Elastic IP and security group. EC2 creates its root volume and primary private network interface implicitly. The local Terraform boundary validates the account-owned VPC/subnet and pinned AMI.

## Five-day maximum hold estimate

Use five days × 24 hours = 120 hours. Prices are verified Mumbai USD public list-rate inputs from the project's catalog as of 21 December 2026.

| Component | Calculation | Five-day cost |
|---|---|---:|
| EC2 t3.micro On-Demand Linux | 120 h × $0.0112/h | $1.34400 |
| 8 GiB gp3 root volume | 8 × $0.0912/GiB-month × 120/720 | $0.12160 |
| 8 GiB gp3 standalone volume | 8 × $0.0912/GiB-month × 120/720 | $0.12160 |
| One allocated Elastic IP | 120 h × $0.005/h | $0.60000 |
| Security group, existing VPC/subnet, private ENI | No separate hourly resource fee for the proposed configuration | $0.00 |
| **Total fixture cost for 120 hours** | | **$2.18720 (approximately $2.19)** |

The EC2 has no auto-assigned public IPv4. The separate allocated EIP costs $0.005/h whether unassociated or associated. Both EBS volumes remain charged when the instance is stopped until the volumes are deleted. The AWS-managed encryption configuration has no added customer-managed key monthly fee; incidental request charges, data transfer, taxes and existing account usage are outside the estimate. The gp3 baseline IOPS and throughput are included. Sources: [AWS public EC2 price file for Mumbai](https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/Asia%20Pacific%20%28Mumbai%29/Linux/index.json), [AWS EBS price file](https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ebs.json), [public IPv4 pricing](https://aws.amazon.com/vpc/pricing/).

If all fixtures were approved for removal after one hour, the illustrative workload cost would be about $0.0182, subject to actual AWS billing and minimum durations. If EC2 ran for one hour but all disks/EIP were held for 120 hours, the estimate would be $0.8544. Keep fixtures only for approved test windows and review cleanup directly afterward. Do not rely on automatic cleanup from the governance engine.

The prior existing workload report estimated $0.02432 per 24 hours. The proposed new fixtures would add approximately $0.43744 per 24 hours at unchanged state. The already deployed inactive governance infrastructure is estimated at $0.04–$0.06 for five days. Each separately approved manual governance run is estimated below $0.01 at this inventory size. A five-day fixture hold plus inactive governance is approximately $2.23–$2.25 before credits, existing workload charges or further scan invocations.

## Targeted testing sequence

Each action below has a separate approval boundary. Preparing this plan does not authorize creation or testing.

| Stage | Action after approval | Acceptance evidence |
|---|---|---|
| 1. Fixture creation | Apply the exact saved fixture Terraform plan | Fixture-specific IDs, valid owner tags on EC2/root, deliberately absent owner on standalone EBS/EIP, isolated group, public IPv4 absent on instance, no schedule or owner writes enabled |
| 2. Initial fixture scan | Invoke one manual read-only workflow | All fixture IDs included; expected running, unattached, unused IP, ownership and creation findings; one email and known estimated costs |
| 3. Attachment/association changes | Separately approve attachment of standalone volume and association of EIP to the fixture EC2 only, and then a separate report invocation | Resources become attached/associated; related IDs correct, storage/IP cost continues, unused findings change |
| 4. State change | Separately approve stopping only the POC fixture EC2 and then one report invocation | Stopped state, no future compute projection; storage and allocated IP charges remain |
| 5. Ownership write demonstration | Approve exact fixture creator ARN-to-email mapping and allowlist, reviewed engine flag/IAM changes, and one scoped workflow invocation | Only missing/blank fixture owner values are populated where provenance is reliable; existing nonblank and unrelated resources unchanged; report preserves original finding and tag result |
| 6. Terraform drift and IAM preventive checks | Review Terraform plan after an approved external tag change. Separately approve IAM dry-run permission checks using the dedicated provisioning role | External owner drift is preserved; compliant create-time tags are maintained; dedicated role's region/tag conditions behave as expected. No actual additional workload creation required for permission dry-runs |
| 7. Cleanup | Review and approve fixture-only destruction plan, following any separately approved detachment/disassociation needed | Fixture EC2 and root volume removed, standalone volume and EIP removed, isolated security group removed, existing workloads and governance infrastructure preserved |

Assuming the pre-existing inventory remains unchanged, Stage 2 should report two EC2 instances (one running and one stopped), three EBS volumes (two attached and one unattached), and one unassociated EIP. Expect four missing-owner rows (two existing + unattached fixture EBS and EIP). The two new owned fixture records should have valid create-time owner tags. Creation-today findings depend on the IST date and confirmed creation evidence. All counts and estimated costs are validated against actual read-only resource metadata after the separately approved fixture deployment and scan.

## Scope guard for fixtures and testing

No new resources or live tests have been run during plan preparation. The actual saved fixture plan, its hash, create-time tag values and exact add/change/destroy count are presented separately for review before any apply. Owner-tag writes and scheduling remain disabled. Cleanup of fixtures is an operator-controlled Terraform destroy plan, never an action in the Cloud Custodian runtime.
