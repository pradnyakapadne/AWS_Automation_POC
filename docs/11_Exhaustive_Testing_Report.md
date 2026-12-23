# Cloud Custodian Phase 1 exhaustive testing report

**Audience:** technical reviewers, QA, cloud architects and POC stakeholders.  
**Test period:** 21–22 December 2026.  
**Environment:** approved standalone AWS account (Mumbai `ap-south-1`), Phase 1 only.  
**Overall result:** PASS for the agreed functional, IaC, preventive-control and fixture cleanup acceptance tests.

This report consolidates the local validation, deployment verification, five actual manual workflows, resource lifecycle changes, scoped owner tagging, Terraform drift check, IAM preventive permission tests and approved cleanup. It references private evidence instead of embedding credentials, owner mappings, recipient lists or Terraform plans in documentation. The live scope was restricted to the original account and three governed resource types. Cost figures are USD list-rate projections before credits and taxes; actual usage is billed by AWS.

## 1. Test approach and environments

| Test level | Method | Acceptance |
|---|---|---|
| Offline local | Python unit/integration tests, synthetic AWS SDK responses, Terraform mock provider, schema, packaging and previews | Behaviors reproducible without authenticated AWS API operations |
| Deployment | Review saved Terraform plans and verified read-only AWS metadata | Correct resources, configuration, permissions and versions in approved account |
| Functional | Separate manual Standard Step Functions runs and direct AWS evidence comparisons | Expected observed state, findings, cost projection, S3 report and SES delivery |
| Resource usage | Approved fixture create, attach/associate and stop operations | Changes in actual states and subsequent report findings |
| Owner tagging | Approved exact resource ARN write scope, mapping, tagged-resource readback and CloudTrail | Exactly two owner updates; all other resources preserved |
| IaC | Read-only plan against fixture state | External owner values retained in plan; unrelated drift identified |
| Preventive IAM | Dedicated role session, `DryRun=true` and IAM principal policy simulation | Missing/empty denied, compliant allowed, region control enforced |
| Closure | Dependency removal, reviewed fixture-only destroy plan and AWS readback | Six fixture objects removed or terminated; existing workloads and governance preserved |

## 2. Local test and packaging results

The initial local safety checks are preserved in [local validation evidence](../evidence/local-validation.md). The final regression suite was rerun after cleanup. All listed Python checks use synthetic resources and dummy credentials. No test requires new AWS resources.

### 2.1 Python suite

| ID | Test case | Result |
|---|---|---|
| L01 | Initial S3 publication verifies written manifest and previous active version behavior | Pass |
| L02 | Custodian YAML schema, supported resource/filter rules and safety guards | Pass |
| L03 | Run pins the selected manifest for repeat handling | Pass |
| L04 | Invalid or missing release fails safely | Pass |
| L05 | Actual Custodian candidate filters on synthetic EC2/EBS/EIP inventory | Pass |
| L06 | Timezone-aware run identity and IST report-date boundary | Pass |
| L07 | Successful CloudTrail creation event correlation and conflicting identities | Pass |
| L08 | Normalization, relationship, cost estimate, unknown-rate and HTML rendering behavior | Pass |
| L09 | Existing owner preserved by the tagging guard | Pass |
| L10 | Deferred email creates evidence without SES permission | Pass |
| L11 | Duplicate/uncertain email handling suppresses repeated sends | Pass |
| L12 | Scanner lock conditional acquisition and release | Pass |
| L13 | Busy scanner skips without touching evidence | Pass |
| L14 | Scanner releases lease when scanning raises an exception | Pass |
| L15 | Real Custodian single-resource tag action using SDK stub (EC2, EBS and EIP subtests) | Pass |
| L16 | Real Custodian inventory and candidate matching with SDK stub | Pass |
| L17 | Denied source becomes partial/failed coverage rather than a misleading zero count | Pass |

Final Python result **17 passed, 3 subtests passed**. Nine upstream datetime deprecation warnings were emitted by Custodian; the assertions passed. [Final pytest log](../build/preflight/final-pytest-validation.log).

### 2.2 Terraform and artifacts

| ID | Test case | Result |
|---|---|---|
| T01 | Common mocked plan, versioned protected bucket, reporter disabled when email configuration absent | Pass |
| T02 | Common rejects email enablement without configured sender/recipients | Pass |
| T03 | Engine inactive schedule, no owner permission, unreserved concurrency and existing-table lease | Pass |
| T04 | Engine exact-target, absent-owner conditional tagging permission | Pass |
| T05 | Engine rejects enabling owner writes without resource scope | Pass |
| T06 | Fixture mocked plan confirms minimal EC2/disk/IP configuration, isolated group and test owner layout | Pass |

The final common-stack test initially read the deployed SES variables instead of its intended disabled scenario, causing two assertions to fail. The test file was corrected to explicitly set synthetic empty sender/recipient values and the desired delivery flag, preserving the actual module configuration. The test was then rerun. The initial output is retained in [initial mock test log](../build/preflight/final-terraform-common-test-initial.log). Final results are in the [common](../build/preflight/final-terraform-common-test.log), [engine](../build/preflight/final-terraform-engine-test.log) and [fixture](../build/preflight/final-terraform-fixtures-test.log) logs.

| Additional validation | Result/evidence |
|---|---|
| c7n action-free release schema | Nine policies validated, [log](../build/preflight/final-policy-validation.log) |
| Format and provider schema | Terraform fmt and validation of all three stacks, [format](../build/preflight/final-terraform-format.log), [common](../build/preflight/final-terraform-common-validate.log), [engine](../build/preflight/final-terraform-engine-validate.log), [fixture](../build/preflight/final-terraform-fixtures-validate.log) |
| Dependency lock/audit | Runtime c7n 0.9.53, 21 runtime packages; dated public advisory audit found no known vulnerabilities, [local evidence](../evidence/local-validation.md) |
| Linux/AMD64 scanner build and network-disabled import/policy smoke test | Pass, reviewed image and nine policies |
| Reporter ZIP import | Pass, handler/SDK and price catalog |
| Synthetic report | HTML/JSON/text generated, [preview](../build/preview/report.html) |

## 3. AWS deployment and publication verification

| ID | Operation | Actual result | Evidence |
|---|---|---|---|
| D01 | Read-only account, service quota, SES, budget and AWS name-collision preflight | Approved Mumbai account validated; 10 unreserved Lambda executions; existing SES identity; existing budget observed | [Preflight](../build/preflight/common-stack-review.md) |
| D02 | Common stack deployment | 21 added, 0 changed, 0 destroyed; follow-up plan no differences | [Common deployment](../build/preflight/common-02-deployment.md) |
| D03 | Runtime image publication | Successful immutable ECR release; digest verified by tag and digest; image size 219,923,891 bytes | [Image verification](../build/preflight/ecr-publication-review.md) |
| D04 | Initial S3 policy release | Three YAML files, nine policies, exact version/hash/readback and active manifest verified | [Policy release](../build/preflight/s3-policy-publication-review.md) |
| D05 | Engine deployment | 13 added, zero changes/deletions; eight supplemental checks, no drift; schedule and owner writes disabled | [Engine verification](../build/preflight/engine-01-deployment.md) |
| D06 | Fixture planning/deployment | Five additions, no other change; six direct checks and instance health OK, post-apply plan no differences | [Fixture verification](../build/preflight/fixture-01-deployment.md) |
| D07 | Owner-write configuration enablement | One addition, one update, zero deletions; 15 pre and 21 post checks; scope confirmed; no engine drift | [Enablement verification](../build/preflight/owner-write-deployment.md) |
| D08 | Owner-write configuration disablement | Zero additions, one update, one inline-policy deletion; 22 pre and 22 post checks; engine no drift, tags preserved | [Disablement verification](../build/preflight/owner-write-disable-deployment.md) |

The Lambda concurrency limit was discovered during preflight and the scanner design changed to a DynamoDB lease on the existing delivery table rather than reserved concurrency. A temporary CloudWatch endpoint DNS error during common-stack supplemental configuration queries was reconciled by the successful full Terraform refresh. No account plan or existing budget was modified. The initial account credit balance was a point-in-time observation; a fresh billing statement was not part of the six-task closeout.

## 4. Five manual live workflow results

All five workflows completed `SUCCEEDED` with complete EC2, EBS and EIP sources, one scanner and one reporter task, and one SES Send and Delivery metric. The evidence readbacks matched the selected S3 release/version, resource records, HTML/JSON and frozen delivery payload. No unexpected workflow occurred. The first run used only pre-existing inventory, and the subsequent four ran during the controlled fixture testing period.

| Run | IST time | Duration | EC2 / EBS / EIP | Cost/day | Outcome |
|---|---|---:|---|---:|---|
| V01 [First read-only](../build/live-test/first-live-20261221T153706Z-3d255a46/test-result.md) | Dec 21 21:07 | 12.375 s | 1 / 1 / 0 | $0.02432 | Existing stopped EC2 and attached EBS, two missing owners, zero writes |
| V02 [Initial fixture scan](../build/live-test/targeted-live-20261221T160226Z-fffde95e/test-result.md) | Dec 21 21:32 | 7.875 s | 2 / 3 / 1 | $0.46176 | One running EC2, unattached EBS, unassociated EIP; 45/45 checks |
| V03 [Attachment/association comparison](../build/live-test/comparison-live-20261221T160952Z-e9116b44/test-result.md) | Dec 21 21:39 | 7.649 s | 2 / 3 / 1 | $0.46176 | Unused disk and IP findings cleared; 54/54 checks |
| V04 [Stopped-state comparison](../build/live-test/stopped-state-live-20261221T161854Z-246ede86/test-result.md) | Dec 21 21:48 | 7.610 s | 2 / 3 / 1 | $0.19296 | Two stopped EC2; compute cost removed; 54/54 checks |
| V05 [Owner tagging](../build/live-test/owner-write-live-20261222T042302Z-4d796848/test-result.md) | Dec 22 09:53 | 8.602 s | 2 / 3 / 1 | $0.19296 | Two exact owner writes plus audit; 53/53 checks |

### 4.1 Detailed usage classification matrix

| Expected condition | V01 | V02 | V03 | V04 | V05 |
|---|---:|---:|---:|---:|---:|
| Running EC2 | 0 | 1 | 1 | 0 | 0 |
| Stopped EC2 | 1 | 1 | 1 | 2 | 2 |
| In-use EBS | 1 | 2 | 3 | 3 | 3 |
| Unattached EBS | 0 | 1 | 0 | 0 | 0 |
| Associated EIP | 0 | 0 | 1 | 1 | 1 |
| Unassociated EIP | 0 | 1 | 0 | 0 | 0 |
| Original missing-owner findings | 2 | 4 | 4 | 4 | 4 |
| Final missing owner values | 2 | 4 | 4 | 4 | 2 |
| Valid owner values | 0 | 2 | 2 | 2 | 4 |
| Created today (IST) | 0 | 4 | 4 | 4 | 0 |
| Owner writes | 0 | 0 | 0 | 0 | 2 |
| Unknown-rate rows | 0 | 0 | 0 | 0 | 0 |

All expected counts matched actual resource metadata. The fixtures were created on Dec 21; V05 ran on Dec 22, so their `created_today` flag changed to no. The V05 report retains four original findings and two applied rows with final valid owner status for auditability. The direct post-test resource inventory had only two missing owners (both outside fixture scope). The raw pre-write policy output and cost-enriched report were reconciled.

### 4.2 Resource relationship mutation cases

| ID | Expected change | Actual verification |
|---|---|---|
| R01 | Additional 8 GiB gp3 EBS attached to fixture EC2 | Attached to `/dev/sdf`, `in-use`, deletion on instance termination disabled |
| R02 | Existing fixture EIP associated with primary ENI | Verified association ID and relationship to same fixture EC2 |
| R03 | No unrelated changes during relationship operations | 15/15 checks, other states/tags and two previous workflows preserved; [evidence](../build/preflight/fixture-01-attachment-association-verification.json) |
| R04 | Normal stop of only fixture EC2 | Stopped with both EBS attachments and original EIP allocation/association intact; 15/15 checks, [evidence](../build/preflight/fixture-01-stop-verification.json) |

### 4.3 Cost reconciliation

The dated Mumbai rate catalog used $0.0112/hour for running t3.micro shared Linux On-Demand, $0.0912/GiB-month for baseline gp3 and $0.005/hour for the standard allocated public IPv4. A 720-hour illustrative month is used to convert storage to a daily projection.

| Resource / calculation | Daily cost USD |
|---|---:|
| t3.micro running compute = 24 × 0.0112 | 0.26880 |
| Stopped compute | 0.00000 |
| Each 8 GiB gp3 = 8 × 0.0912 ÷ 720 × 24 | 0.02432 |
| One EIP = 24 × 0.005 | 0.12000 |
| All six resources before fixture stop = 0.26880 + 3 × 0.02432 + 0.12000 | 0.46176 |
| All six after fixture stop = 3 × 0.02432 + 0.12000 | 0.19296 |
| Five-day projected running compute reduction = 5 × 0.26880 | 1.34400 |

Every measured scan returned the correct known subtotal and no unknown price rows. Association/attachment changed usage findings but preserved capacity/allocation charges. Stopping removed only the running-compute projection. Owner tagging preserved the cost estimates. Estimated incremental manual workflow costs were approximately $0.0006 for V01 and $0.0005 for each later small run, for approximately $0.0026 total incremental governance invocation cost before credits, excluding fixed idle overhead and fixture charges. These are estimates derived from measured billed durations and observed service evidence, not settled billing amounts.

### 4.4 Report and delivery evidence

| Run | Evidence-sized objects | SES evidence |
|---|---|---|
| V01 | 18, 34,400 bytes | [One send and one delivery](../build/preflight/first-live-test-ses-metrics.json) |
| V02 | 18, 74,410 bytes | [One send and one delivery](../build/live-test/targeted-live-20261221T160226Z-fffde95e/ses-metrics.json) |
| V03 | 18, 76,273 bytes | [One send and one delivery](../build/live-test/comparison-live-20261221T160952Z-e9116b44/ses-metrics.json) |
| V04 | 18, 70,972 bytes | [One send and one delivery](../build/live-test/stopped-state-live-20261221T161854Z-246ede86/ses-metrics.json) |
| V05 | 18, 68,492 bytes | [One send and one delivery](../build/live-test/owner-write-live-20261222T042302Z-4d796848/ses-metrics.json) |

All five deliveries were supported by `SENT`, a message ID and regional SES CloudWatch Send/Delivery datapoints; no bounce, reject or complaint data appeared in the checked windows. This corroborates mail-server delivery. Recipient inbox receipt was not directly independently confirmed. Per-run evidence links above contain the private report outputs and source verification records.

## 5. Owner-tagging demonstration

| ID | Acceptance | Result |
|---|---|---|
| O01 | Confirm the exact creator of standalone EBS and allocated EIP using successful CloudTrail creation events and cache | Pass; both same exact IAM user, [provenance](../build/preflight/owner-tag-creation-preflight.json) |
| O02 | Prepare IAM permission scoped to the two exact resource ARNs, region, `poc_id`, owner key, approved value and absent owner | Pass; reviewed exact plan, local mock checks and deployed statement |
| O03 | Enable only Lambda owner settings and temporary inline policy; keep schedule disabled | Pass; 21 post-deploy checks, four prior executions unchanged |
| O04 | One live owner-tagging run records verified apply to missing EBS/EIP owners | Pass; exactly two applied via scanner role |
| O05 | Re-read both owner tags and preserve all other state/relationships/tags | Pass; all six live records reconciled and complete tag set has exactly two additions |
| O06 | Audit API evidence for both changes | Pass; exactly two successful CreateTags from scanner role on approved targets, [audit](../build/live-test/owner-write-live-20261222T042302Z-4d796848/cloudtrail-owner-write-audit.json) |
| O07 | Restore disabled baseline and preserve tagged values pending drift test | Pass; temporary CreateTags policy removed, Lambda owner settings cleared, all four valid owners retained |

## 6. Terraform owner-tag drift test

The read-only fixture plan detected both owner tags as externally added. Planned `tags` and `tags_all` retained both values and the exact standalone EBS and allocated EIP IDs. Both plan entries had action `no-op`. Direct metadata before and after matched the original post-tagging state. The 8 before, 9 after and 14 plan-inspection checks passed.

The full plan separately revealed a fixture EC2 replacement because the manually associated EIP caused AWS provider `associate_public_ip_address` to appear `true`, conflicting with the original creation setting `false`. The plan would replace the stopped EC2 and its original root volume and disrupt the data disk/IP relationships. This replacement was identified and the plan was kept unapplied. Later cleanup removed those relationships and generated a distinct destroy plan. [Detailed drift evidence](../build/preflight/fixture-01-iac-drift-result.md).

## 7. IAM preventive tests

The approved test used the dedicated provisioner role with temporary credentials, actual `DryRun=true` calls in Mumbai, and IAM policy simulation for the regional restriction. The deployed policy matched Terraform state. The role enforces a present, nonempty owner value; the scanner handles email format/approved-identity decisions separately.

| Test request | Expected | Actual |
|---|---|---|
| RunInstances, instance absent / root absent | Denied | Pass |
| RunInstances, instance absent / root valid | Denied | Pass |
| RunInstances, instance valid / root absent | Denied | Pass |
| RunInstances, instance empty / root empty | Denied | Pass |
| RunInstances, instance empty / root valid | Denied | Pass |
| RunInstances, instance valid / root empty | Denied | Pass |
| RunInstances, both valid | Authorized dry run | Pass |
| CreateVolume owner absent | Denied | Pass |
| CreateVolume owner empty | Denied | Pass |
| CreateVolume owner valid | Authorized dry run | Pass |
| AllocateAddress owner absent | Denied | Pass |
| AllocateAddress owner empty | Denied | Pass |
| AllocateAddress owner valid | Authorized dry run | Pass |

Region simulation checks each create operation:

| Action | Mumbai context | Hypothetical outside-Mumbai context |
|---|---|---|
| RunInstances | Allowed | Explicit deny |
| CreateVolume | Allowed | Explicit deny |
| AllocateAddress | Allowed | Explicit deny |

Result **13/13 dry runs, 6/6 IAM principal-policy simulations, 13/13 safety checks passed**. The outside-region test was performed using simulation context. All real creation permission calls targeted Mumbai with DryRun enabled. AWS inventory and tags were preserved. [Detailed IAM test evidence](../build/preflight/iam-preventive-dryrun-result.md).

## 8. Cleanup and final preservation checks

| Case | Actual result |
|---|---|
| Preliminary plan | Four AWS managed fixture entries plus local Terraform boundary; 20 pre and 22 post tests passed |
| Authorized dependency removal | Additional volume became available; EIP became unassociated while allocation preserved; eight relationship checks passed |
| Final destroy plan | 0 add, 0 change, 5 destroy, exact same fixture IDs; 18 pre-plan checks |
| Final pre-apply checks | 18/18, all scope/relationship conditions satisfied |
| Fixture deletion | Terraform 0 added, 0 changed, 5 destroyed |
| Direct post-deletion metadata | 15/15; fixture EC2 terminated; two EBS volumes, EIP, ENI and security group absent |
| Terraform state preservation | Fixture managed state empty; engine/common state hashes retained |
| Pre-existing workload | One stopped EC2 and one attached EBS, both original owner values and relationships; zero EIP after fixture release |
| Governance retained | Both Lambdas active, digest and active release unchanged, S3 versioning, DynamoDB and SES verified, disabled schedule/writes, same five successful executions |

[Verified fixture cleanup record](../build/preflight/fixture-01-cleanup-completed.md). The fixture-only cleanup eliminates the estimated $0.84320 five-day continued test workload cost. The governance service remains deployed and idle. The test disks and released test IP are gone, while the previously existing instance/volume and all governance state remain intact.

## 9. Boundaries of completion

The tests above verify the agreed Phase 1 functional scope. End-to-end CI/CD remains pending. Local validation and artifact builds passed, and a manually triggered GitHub Actions validation workflow file exists. AWS publication and deployment were completed through approved manual operations; a hosted CI/CD completion test has yet to be conducted. Daily scheduled execution is configured and disabled, so the first scheduled-run test remains pending activation. Automatic owner tagging passed the scoped live demonstration and was disabled afterward; future operational enablement requires an approved scope and mapping. A live subsequent policy-release update/rollback, exact billed spend/credit usage, actual end-user inbox placement, ongoing workload utilization and a full governance teardown are separate matters. See the [completion report](12_POC_Completion_Report.md#pending-operational-tasks) for current disposition and all audience guides.
