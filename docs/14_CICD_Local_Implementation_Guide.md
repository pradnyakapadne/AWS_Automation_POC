# Cloud Custodian CI/CD implementation and release guide

**Status:** Local implementation and offline testing are complete. Repository publication, hosted workflow validation, GitHub deployment environment configuration, AWS authentication/bootstrap, state migration and a verified end-to-end AWS release are pending separate authorization.

**Repository:** [pradnyakapadne/AWS_Automation_POC](https://github.com/pradnyakapadne/AWS_Automation_POC), with `main` as the release branch. Verify public visibility and deployment protection availability before enabling AWS release jobs. The approved AWS scope is the existing standalone account in Mumbai (`ap-south-1`).

## 1. How the pipeline works

```mermaid
flowchart TD
    A[Pull request or main branch push] --> B[Offline CI: tests and builds]
    B --> C[Reviewed source revision]
    C --> D[Manual image release and validation]
    D --> E[Approval: publish image]
    E --> F[ECR: verified immutable digest]
    C --> G[Manual policy validation]
    G --> H[Approval: activate S3 policy release]
    F --> I[Approval: prepare private Terraform plan]
    C --> I
    I --> J[Private S3 saved plan and checksum]
    J --> K[Separate approval: apply exact saved plan]
    K --> L[Verified Lambda update]
    L --> M[Separate approval for a read-only workflow test]
```

CI continuously checks source quality, policy validity, Terraform configuration, and the scanner/reporter builds. CD prepares and releases a tested artifact using individually approved actions. GitHub Actions obtains temporary AWS credentials through OpenID Connect (OIDC) only within the associated protected deployment environment.

Separate policy releases update the three YAML policy files and active manifest in versioned S3. The policy workflow has its own validation and publication path without Docker or Terraform commands. Routine changes to supported policies use this workflow.

## 2. Local deliverables

| File | Role |
|---|---|
| [local-validation.yml](../.github/workflows/local-validation.yml) | Run on pull requests, main pushes, manual dispatch and workflow calls. Python tests, policy validation, mocked Terraform tests, dependency audit, ZIP, preview and scanner Docker build/import. |
| [image-release.yml](../.github/workflows/image-release.yml) | Validate the revision, wait for the protected environment approval, build and smoke-test an image from the same revision, publish it with a unique immutable tag and verify its digest. |
| [policy-release.yml](../.github/workflows/policy-release.yml) | Validate and independently publish or roll back the active S3 policy manifest. Verify object versions and checksums, and require a compatible active Custodian runtime. |
| [terraform-plan.yml](../.github/workflows/terraform-plan.yml) | Prepare a code-only Terraform plan after approval. Store the exact plan and, for the reporter, exact ZIP privately in S3 with the release manifest. |
| [terraform-apply.yml](../.github/workflows/terraform-apply.yml) | Require a separate approval with the exact reviewed commit, manifest version and plan SHA-256. Apply the saved plan and verify Lambda package and Terraform convergence. |
| [infra/cicd](../infra/cicd/) | Bootstrap for a dedicated state bucket, four scoped release roles, and optionally a GitHub OIDC provider if the approved account has none. |
| [cicd_release.py](../scripts/cicd_release.py) | Verify account, role, main revision, existing state, private configuration, package identity, plan scope, checksums, drift and deployment results. |
| [test_cicd_release.py](../tests/unit/test_cicd_release.py) | Synthetic code-only release, artifact integrity and workflow approval configuration tests. |

Both common and engine Lambda releases are supported. Engine plans require the approved ECR image digest. Common plans build and save the exact reporter ZIP from the source revision. Release plans must contain exactly one in-place code change, preserve Lambda configuration, and have zero other resource changes or drift. IAM, recurring scheduling, ownership settings and infrastructure changes receive their own reviewed operator-led plan.

## 3. Safe first publication to the public GitHub repository

Complete only after the repository owner authorizes publishing the source.

1. Review the current local source, public documentation, Terraform examples and workflow files. Everything committed, workflow logs, inputs and source-built artifacts can be publicly visible.
2. Verify `.gitignore` exclusions. Keep AWS credentials, actual account configuration, SES recipients, real owner identities, Terraform state/history, backend configuration, raw plans, private AWS evidence and the supplied original documents in the local private workspace. Do not copy them into issues, commit messages, public artifacts or workflow inputs.
3. Initialize local Git only after the source review and publication approval. Use `main` as the branch, add the exact approved GitHub remote, stage the reviewed file list, inspect the staged contents and commit. A private approval reference is an opaque ID only, with its actual details retained privately.
4. Push the reviewed initial commit. Handle an existing remote README/initial commit by inspecting the remote and merging safely. Verify the remote repository and branch after publication.
5. Review the first automatic Offline POC validation run under the Actions tab. Verify all stages complete and public logs and artifacts contain only synthetic data and source-built material.
6. Protect `main` with reviewed pull requests and the validation check. Limit write/admin access to trusted maintainers.

The public GitHub Free plan supports protected environments and required reviewers. Standard hosted runners are free for public repositories. [GitHub environment setup](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

## 4. Configure deployment environments after publication

Create all four environments in repository **Settings → Environments** and verify their protection before enabling any AWS workflow.

| GitHub environment | Authorized AWS role | Scope |
|---|---|---|
| `poc-image-publish` | `custodian-poc-ci-image-publisher` | Existing scanner ECR repository authentication, upload, verification |
| `poc-policy-publish` | `custodian-poc-ci-policy-publisher` | Existing policy prefix and versioned active manifest |
| `poc-terraform-plan` | `custodian-poc-ci-tf-plan` | Read managed resources/state/config, lock state, write private plan objects |
| `poc-terraform-apply` | `custodian-poc-ci-tf-apply` | Read managed resources/private artifacts, lock/write state, update the existing two Lambda code packages |

For each environment, restrict deployment branches to `main`, configure required reviewers, disable administrator bypass, and confirm the authorized reviewer can approve a run separately from the person dispatching it. Enable prevention of self-review when a separate authorized GitHub reviewer is available. The private approval record must include the exact scope, expected package/plan, five-day estimate and the user's explicit authorization. If the owner is the sole GitHub reviewer, agree the dispatch/review procedure before AWS setup. If required protections cannot be verified, use the approved local operator release process.

Add an environment secret called `AWS_ACCOUNT_ID` with the approved account ID only after authorization for CI/CD setup. OIDC uses the exact repository/environment subject and `sts.amazonaws.com` audience. GitHub repositories created since July 15, 2026 include the permanent owner and repository IDs in this subject, using `repo:OWNER@OWNER_ID/REPO@REPO_ID:environment:ENVIRONMENT`. Verify the subject against the actual repository identity and AWS CloudTrail before release. [GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc). Long-lived AWS credentials are unnecessary. The repository variable `AWS_RELEASE_ENABLED` must remain absent or set to `false` until state migration, IAM verification and environment protections are approved and complete.

## 5. Bootstrap the AWS backend and temporary roles

The new independent Terraform module is prepared locally. Its state remains operator-managed in a private local location. This step requires an individually approved AWS read-only preflight followed by a separately approved bootstrap plan/apply.

1. Verify the approved account and region, existing ECR repository, S3 policy bucket, Lambda functions, state files and GitHub OIDC provider. Check that the proposed state bucket and four role names do not conflict.
2. Create private `infra/cicd/terraform.tfvars.json` using the actual AWS account. Use `create_oidc_provider=false` if the GitHub provider exists. Review the provider and its STS audience before reuse. Set it to `true` only in an approved plan that creates the missing provider. Retain the original choice in the bootstrap configuration. The managed OIDC provider has Terraform destruction protection.
3. Prepare and review an exact Terraform plan for the independent bootstrap module. Expected scope is a private S3 bucket with versioning, SSE-S3 encryption, bucket-owner enforcement, public-access blocking, TLS policy, seven-day plan artifact expiry; four IAM roles and scoped inline policies; and at most the one GitHub OIDC provider.
4. Present the exact planned operations and estimates for user approval before applying. Verify the bucket controls, role trusts, permission scopes and OIDC after application.
5. Retain the bootstrap state and plans privately. The state bucket has force destruction disabled and Terraform destruction protection.

The state bucket name is `custodian-poc-<approved-account>-ap-south-1-cicd-state`. Raw state, configuration and plans are private AWS data.

| Private object | Purpose |
|---|---|
| `state/common.tfstate` | Existing common stack state |
| `state/engine.tfstate` | Existing engine stack state |
| `state/common.tfstate.tflock`, `state/engine.tfstate.tflock` | Native Terraform S3 state locks |
| `config/common.tfvars.json` | Approved private common configuration |
| `config/engine.tfvars.json` | Approved private engine configuration. Engine code release supplies its exact reviewed digest. |
| `plans/<stack>/<run-id>-<attempt>/manifest.json` | Version-pinned release metadata, plan checksum and artifact references |
| `plans/<stack>/<run-id>-<attempt>/release.tfplan` | Saved Terraform plan |
| `plans/common/<run-id>-<attempt>/reporter.zip` | Exact reporter ZIP used for the plan |

Only the `plans/` prefix expires automatically. Terraform state/configuration versions remain available. GitHub stores the source-built scanner image archive for one day for the approval-gated image job.

## 6. Migrate existing Terraform state safely

The current common and engine state files already manage deployed resources. The bootstrap module alone will not move them. Each state migration and private configuration upload requires its own approved scope and estimated five-day cost.

1. Back up the original local state files and private configuration in a restricted local location. Record state lineage, serial, exact managed resource IDs and approved settings privately. Preserve the current reporter ZIP before preparing a no-change migration check.
2. For one stack at a time, copy its existing `backend.tf.example` to the ignored `backend.tf`. Review the planned migration to its exact state key and confirm the destination is empty or reconciled. Use Terraform S3 backend configuration specifying the private bucket, the exact key above, `ap-south-1`, `use_lockfile=true` and `encrypt=true`. The operator-run migration uses `terraform init -migrate-state` with this reviewed backend configuration after approval.
3. Verify state lineage, serial, managed resource IDs and outputs after migration. Generate a read-only plan using the same original private variables and saved artifacts. Require zero infrastructure changes. Stop for review if any state or proposed changes differ.
4. Upload the exact current private variables to the stack's approved, versioned `config/` key after separate approval. Verify versions and hashes privately. Keep the engine private configuration's image URI synchronized with the actually deployed digest for future operator-led plans (a CI engine release supplies its reviewed digest explicitly).
5. Repeat for the other stack. Keep fixture and bootstrap state independent. Ensure the user's approved operator retains state and variable access.

The hosted release script requires an existing versioned remote state containing the intended Lambda and refuses a checkout containing local state. A hosted plan uses its Linux checkout path for the reporter ZIP. The first common code plan may therefore include the reporter package filename changing from the original Windows checkout path. Review the resulting code update and hash. For future operator-led common plans from Windows, review any filename-only differences before apply.

[Terraform S3 backend and locking](https://developer.hashicorp.com/terraform/language/backend/s3).

## 7. Approved release procedure

### Scanner Docker image

1. Identify the reviewed `main` commit. Open **Actions → Publish scanner image (approved)** and dispatch the job with the opaque approval reference after the user authorizes the image-publication operation.
2. The validation job installs pinned dependencies, runs local-equivalent tests, builds a Linux/AMD64 Docker image from the digest-pinned Lambda base and smoke-tests the import without networking.
3. Verify the CI result and review the exact revision, publication scope and cost before authorizing the protected `poc-image-publish` job. GitHub pauses for required-reviewer approval before accessing AWS.
4. The approved job rebuilds the same revision and smoke-tests the actual image to be published, assumes the ECR publisher role, logs in with a temporary token, pushes a unique tag and reads the digest back twice from ECR. Record the verified `sha256:...` digest.
5. Image publication completes here. The Lambda update is a separate reviewed Terraform plan and apply below. Retain the preceding approved digest for rollback. Tagged ECR images remain stored until a separately approved cleanup.

### Reporter ZIP and scanner Lambda deployment

1. Dispatch **Prepare private Lambda release plan (approved)** from the approved commit after the user approves private plan creation. Choose `engine` and supply the exact verified image digest for a scanner release. Choose `common` and leave the digest blank for a reporter release.
2. The approved plan job retrieves private variables, initializes the correct remote backend, verifies the existing state, uses S3 locking and runs Terraform with its read-only resource role. It rejects replacements, deletions, resource drift, unknown configuration values, output changes and updates beyond the one Lambda package.
3. Review the safe summary with the intended function, package digest or ZIP hash, revision, manifest key and version, and saved plan SHA-256. The authorized operator can inspect the raw plan privately from the state bucket if needed. Public logs never print the raw Terraform plan or private configuration.
4. Present the exact plan scope, estimated cost and effect. Obtain the user's separate specific approval to apply this plan.
5. Dispatch **Apply reviewed Lambda release plan (approved)** with the same stack/revision, exact saved manifest key/version, plan SHA-256 and deployment approval reference. The reviewed main commit must match the dispatch revision. The protected apply job refuses changed configuration, checksum mismatch, missing package, drift and unexpected actions. Terraform rejects stale saved plans.
6. The apply job applies only the exact saved plan and checks Lambda state, successful update, actual resolved image URI or ZIP hash, and a subsequent converged Terraform plan. Reconcile any error privately before attempting another release.
7. Present the separate scope/cost and obtain approval for a read-only Step Functions smoke test and report delivery. Verify the existing resources, active policies, findings, S3 report and SES delivery in that test.

### Independent policy release

1. Review the proposed YAML changes for EC2, EBS and Elastic IP and validate them locally with `python -m scripts.publish_policies validate`. Policy-only edits must remain within the configured resource support and installed Custodian runtime.
2. After explicit S3 publication approval, dispatch **Publish or roll back policies (approved)** with `operation=publish` and the approval reference. The workflow independently validates policies/tests, waits for its environment approval, then uploads versioned release files and verifies them before activating the manifest.
3. Record the release ID and active manifest version. The next approved scan uses that active release. For rollback, obtain separate approval, choose `operation=rollback` and supply the exact previous active S3 manifest version. The publisher verifies the selected and newly active versions and all referenced files.

Application rollback similarly needs a newly reviewed and approved saved plan using the prior digest or rebuilt/recovered approved reporter package. A broader infrastructure deployment uses the operator-led Terraform review process with separate permissions and approval.

## 8. Cost estimate

No AWS resources were created during local development. Five-day incremental estimate for the eventual small CI/CD deployment/release is based on the prior reviewed POC rates.

| Item | Approximate five-day estimate |
|---|---:|
| Four IAM roles and GitHub OIDC provider | $0.00 |
| Private S3 state, plan and package storage/requests | Under $0.01 |
| One additional approximately 0.22 GB ECR image | $0.004 |
| Small versioned policy release, if approved | Under $0.001 |
| Data transfer and incidental requests | Allow up to $0.02 |
| Total conservative CI/CD allowance for the small release cycle | Up to approximately $0.04 |
| Standard GitHub-hosted runner compute in the public repository | $0.00 |

GitHub artifact storage depends on current account usage and allowance; the one-day image archive is short-lived. Existing inactive POC costs are separate. Recalculate the incremental cost before each specific AWS approval. No new workload resources are needed for this implementation. [ECR pricing](https://aws.amazon.com/ecr/pricing/), [S3 pricing](https://aws.amazon.com/s3/pricing/), [GitHub Actions pricing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

## 9. Offline validation and outstanding acceptance

The local tests exercise the allowed scanner/reporter code updates and reject wrong account, region, digest/hash, unsafe or deferred resource actions, unknown configuration values, drift, output changes and mismatched private artifact versions. Workflow tests check the separation between normal validation and protected release jobs. The bootstrap Terraform mock verifies bucket protections, exact OIDC environment conditions and narrow role permissions. Validation recorded 25 passing Python tests, 25 subtests, seven passing Terraform mock tests, nine valid policies, actionlint checks of all five workflows, Docker and ZIP smoke checks, and a clean runtime dependency audit. See the [local validation record](../evidence/local-validation.md).

Before declaring end-to-end CI/CD complete, verify the first hosted validation run, reviewer protections, OIDC/IAM bootstrap, migrated state, one approved artifact publication, one reviewed code deployment and a separately approved read-only smoke report. The AWS provider's actual read API coverage must be verified with the first authorized remote plan. Investigate any denied read privately and review any permission change before approval.

Daily schedule and operational owner-tagging activation are separate workstreams. Both remain disabled in the retained, previously verified deployment. Their activation and testing require the distinct approvals in the [pending operational implementation plan](13_Pending_Operational_Implementation_Plan.md).
