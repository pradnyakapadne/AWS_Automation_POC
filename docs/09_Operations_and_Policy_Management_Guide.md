# Operations and policy management guide

**Audience:** ongoing operators, platform teams and maintainers of the standalone POC.

## 1. Current operating model

The retained common and engine stacks host the Cloud Custodian service in Mumbai. Manual workflows have been verified. S3 policy files and reports, ECR runtime, DynamoDB locks, Lambda functions, Step Functions, SES and CloudWatch remain available. The scheduler is configured for 17:30 IST daily but is disabled. Automatic owner writes are disabled after successful testing; a separately approved exact scope can be configured in future. CI/CD is developed locally and awaits hosted and AWS release verification. The POC used approved manual AWS publication and deployment after local automated validation.

Before each AWS operation, confirm the account, scope, estimated five-day cost and proposed effect. Obtain the approval required for that operation. Use the existing approved standalone account and identity. Keep real provider configuration, credentials, recipient lists, Terraform plans and state outside source control. Do not use the fixture creation module as a routine prerequisite to scanning existing resources.

## 2. Manually generate a report

Approved manual scan procedure:

1. Use the approved AWS profile and Mumbai region. Check the expected account ID returned by STS and the Lambda configuration. For a read-only report verify the owner-write flag is false and scanner write permission is absent.
2. Obtain separate approval for one workflow and one report to the authorized recipient. A previous small scan was estimated at less than $0.01 before credits.
3. Start a single run with a safe unique ID and real UTC timestamp.

```powershell
# Use only for an individually approved manual scan.
$env:AWS_PROFILE = '<approved-profile>'
$region = 'ap-south-1'
$expectedAccount = '<approved-account-id>'
$actor = aws sts get-caller-identity --profile $env:AWS_PROFILE | ConvertFrom-Json
if ($actor.Account -ne $expectedAccount) { throw 'Wrong AWS account' }
$workflow = terraform -chdir=infra/engine output -raw workflow_arn
$stamp = (Get-Date).ToUniversalTime()
$runId = 'manual-' + $stamp.ToString('yyyyMMddTHHmmssZ') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8)
$payload = @{ mode = 'manual'; run_id = $runId; as_of = $stamp.ToString('o') } | ConvertTo-Json -Compress
$payload | Set-Content -LiteralPath 'build/manual-run-input.json' -Encoding utf8
$execution = aws stepfunctions start-execution --region $region --profile $env:AWS_PROFILE --state-machine-arn $workflow --name $runId --input file://build/manual-run-input.json | ConvertFrom-Json
$execution.executionArn
```

Use AWS Console Step Functions or an authenticated read-only `describe-execution` request with the returned ARN to monitor the workflow to a final result. An uncertain start response requires checking the execution ARN/name before any further invocation. Read the current run's S3 evidence prefix rather than a prior report for the same date. `SUCCEEDED` together with `scan_status=COMPLETE` and `delivery=SENT` means the workflow finished the scan and reporter recorded an accepted SES sending attempt. The overlap path can succeed with a busy lease and no second scan or report.

Verify independently: read manifest identity and source counts; compare report IDs, states and costs; review DynamoDB delivery receipt and SES Send/Delivery metrics. CloudWatch delivery metrics corroborate acceptance by the destination mail server. Inbox placement requires recipient confirmation. Keep raw reports and private evidence according to approved access and retention requirements.

## 3. Publish an updated S3 policy release

Routine supported detection policy changes are independent of Lambda image deployment. The active release is one versioned manifest that references the exact object versions/checksums for the three YAML files. Publication through the scoped role preserves earlier policy versions for rollback.

1. Edit the appropriate YAML under `policies/`. Each type keeps an unfiltered inventory rule and one or more validated action-free detection rules. Check candidate filtering against synthetic resource data.
2. Validate offline using the approved local environment:

```powershell
.\.venv\Scripts\python.exe -m scripts.publish_policies validate
.\.venv\Scripts\python.exe -m pytest -q
```

3. Record the reviewed Git revision, or a reviewed source-bundle SHA-256 if the directory has not been initialized as a Git repository. Obtain approval for the exact release, with its expected storage/API cost. Routine policy release storage and requests at this size were estimated below $0.001.
4. Use an authorized temporary role profile (configured outside the project) that assumes only the policy publisher role. Run the publisher with the correct scope. The first release uses `--initial` if `active.json` does not already exist. For updates omit that guard.

```powershell
# Execute only after approval of this release.
.\.venv\Scripts\python.exe -m scripts.publish_policies publish --account <account-id> --bucket <bucket-name> --poc <poc-id> --profile <publisher-profile> --revision <reviewed-revision> --approved
```

5. Record the unique release ID and active manifest version. Check that all entries match their S3 version IDs and hashes. A new scan must select the active release at its start and pin that selection for retries. Request approval before validating it with a live scan.

## 4. Rollback a policy release

Choose a previous approved active-manifest version and ensure its exact policy objects still exist. Review the previous rules and proposed effect, then request approval for activation.

```powershell
.\.venv\Scripts\python.exe -m scripts.publish_policies rollback --account <account-id> --bucket <bucket-name> --poc <poc-id> --profile <publisher-profile> --manifest-version <approved-version> --approved
```

The script validates the complete referenced release and creates a new active-manifest version. The next separately approved scan uses that release. Keep source history and approved versions available; plan any cleanup of unreferenced release objects separately. Live rollback was outside the completed targeted test sequence; version selection and invalid release handling were checked offline.

## 5. Runtime changes and digest-pinned deployment

**CI/CD status — local development complete.** The [GitHub Actions validation workflow](../.github/workflows/local-validation.yml) defines automated tests and builds. Separate workflows provide reviewed image publication, independent S3 policy release and rollback, private Terraform plan preparation and approved apply. The existing manual operations remain the deployed procedure until hosted verification and AWS setup succeed. See the [CI/CD local implementation guide](14_CICD_Local_Implementation_Guide.md) for the approval sequence and exact workflow inputs.

For runtime/dependency or unsupported resource-type changes, update the code, requirement locks, schemas, resource normalization, cost logic and IAM permissions as applicable. Test locally and rebuild the Linux/AMD64 image. The reporter ZIP has its own build command. Review and approve every publication and deployment separately.

```powershell
# After approval of image publication:
$repo = terraform -chdir=infra/common output -raw ecr_repository_url
$registry = $repo.Split('/')[0]
aws ecr get-login-password --region ap-south-1 --profile $env:AWS_PROFILE | docker login --username AWS --password-stdin $registry
docker tag cloud-custodian-poc:local "${repo}:<reviewed-unique-release-tag>"
docker push "${repo}:<reviewed-unique-release-tag>"
aws ecr describe-images --region ap-south-1 --profile $env:AWS_PROFILE --repository-name '<poc-id>/scanner' --image-ids imageTag='<reviewed-unique-release-tag>'
```

Pin the approved digest in the engine private variables and review the new Terraform plan. Keep the previous approved image/tag available for a separately authorized rollback. Existing policy releases remain versioned. Adding a new supported filter within the existing contract is managed by the policy-release path.

## 6. Schedule and owner-write changes

### Daily reporting

The schedule is `cron(30 17 * * ? *)` with time zone `Asia/Kolkata`, flexible window off. To activate, prepare a reviewed engine plan with `enable_schedule=true` and owner writes still false, estimate additional daily run charges and obtain approval. Verify deployed state and monitor the first separately approved scheduled run. Confirm expected time, report status and SES delivery. The schedule can later be returned to disabled through another reviewed change. Scheduled operation remains a future optional decision rather than part of the completed manual testing.

### Automatic owner tagging

Use a reliable CloudTrail creator identity, approved email allowlist and exact resource IDs. Set `identity_map`, `owner_allowlist`, `owner_write_resource_ids`, `owner_write_require_absent` and `enable_owner_tag_write` in private variables. The absent-only condition supports a tightly scoped demonstration. Review proposed IAM conditions, account and specific ARNs. The automatic writer is designed for missing/blank owner cases, with a separate authorization requirement for the desired scope. The dedicated provisioning role's create-time controls enforce presence/nonempty owner separately.

Approve and verify the configuration, then approve one tagging workflow. Verify before/after actual tag values, the report and CloudTrail. Review and approve disabling the temporary capability afterward. The completed POC exercised both enablement and disablement with no image rebuild or policy release change.

## 7. Troubleshooting

| Observation | Check |
|---|---|
| `PARTIAL` or `FAILED` | Read scan `manifest.json`, source statuses and sanitized Lambda logs. Inspect denied or failed source, policy selection and bounded lookup errors. Fix and review a separately approved rerun. |
| `LOCK_BUSY` | Another scanner held the lease. Inspect execution history and bounded lease state; let an in-progress run finish. |
| `DELIVERY_DISABLED` | Check authorized SES configuration and reporter flag. |
| `AMBIGUOUS` or send failure | Inspect durable DynamoDB delivery record and SES metrics before considering another separately approved send/run. |
| Email accepted without inbox confirmation | Check SES Delivery/Bounce events and the nominated inbox. |
| Owner remains missing | Review proposed owner, event provenance, exact identity mapping, enabled flag and IAM scope. Existing or unapproved resources are outside the write scope. |
| Unknown price | Inspect rate catalog date and resource type/OS/purchase/storage support; update as part of a reviewed runtime change. |
| Terraform proposes replacement | Inspect `replace_paths`, IDs and actual relationships; prepare a corrected or cleanup-specific plan based on the real state. |

## 8. Cost, retention and end-of-POC

The retained inactive governance infrastructure was estimated at $0.04–$0.06/5 days before credits, mainly the CloudWatch alarm, small image/object storage and incidental evidence usage. Previously measured small runs were around $0.0005–$0.0006 each. The deployment plan used a conservative $0.10 five-day allowance for an active small reporting workload. Actual usage is metered. Review the current AWS billing/credit balance and planned budget notifications separately if continuing operations.

Evidence objects are private with a 30-day result lifecycle. Lambda logs retain 14 days; DynamoDB delivery tracking uses TTL. Retain authorized evidence privately before expiry when needed for review. Test fixture cleanup follows a dedicated Terraform destroy plan after dependency checks. The common and engine stacks remain retained for approved future use. Any later complete shutdown of governance must be planned separately, with artifact retention and existing identity protections reviewed.
