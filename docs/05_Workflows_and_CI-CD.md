# Workflows and CI/CD

## Workflow responsibilities

| Workflow | Automatic checks | Approved AWS operation |
|---|---|---|
| `.github/workflows/application.yml` | Dependency audit, Docker build, offline Custodian validation on relevant PRs and `main` changes | Publish, deploy, or roll back the Lambda image |
| `.github/workflows/infrastructure.yml` | Terraform format and validation on relevant PRs and `main` changes | Create a private Terraform plan, then apply that exact reviewed plan |

Pull-request validation has read-only repository permissions and no AWS OIDC
token. Release jobs require the exact repository, `main`, and
`AWS_RELEASE_ENABLED=true`. Both workflows use OIDC and share a release
concurrency group.

## Application workflow

`workflow_dispatch` accepts:

- `operation`: `publish`, `deploy`, or `rollback`.
- `image_digest`: required for `deploy` and `rollback`; it must be a SHA-256
  digest of an image in the existing scanner ECR repository.

### Publish

The workflow generates a tracking release ID from the UTC date, GitHub run ID,
and attempt number. It audits hash-pinned dependencies, builds the image,
validates policies offline, assumes the image-publisher OIDC role, and pushes
the immutable `scanner-<commit-sha>` tag. It reports the verified ECR digest.
The release ID is generated at runtime; there is no approval-reference input.

### Deploy or rollback

Both operations use an exact digest and the existing Lambda function. A normal
deploy also verifies that the digest matches the commit tag for the dispatched
revision. A rollback accepts a previously retained ECR digest. The workflow
waits for the update and verifies the resolved image digest; it does not invoke
the function or modify Lambda configuration.

Both jobs use the `poc-image-publish` GitHub environment. Review its required
reviewers and branch rules before use.

## Infrastructure workflow

Manual dispatch takes no user-supplied operation parameters. On `main` with
`AWS_RELEASE_ENABLED=true`, the workflow:

1. Initializes `infra/` against `state/runtime.tfstate` in the versioned state
   bucket and reads the exact version of `config/runtime.tfvars.json`.
2. Creates a private plan and records its S3 key, version, SHA-256 digest,
   runtime-config version, and generated release ID.
3. Rejects destructive actions in the runtime plan.
4. Waits for the protected `poc-terraform-apply` environment before fetching
   and applying the exact saved plan.
5. Checks that the configuration version and reviewed drift have not changed,
   then verifies Terraform convergence.

The plan role and apply role are separate OIDC roles. The apply role cannot
publish or update the Lambda image; image releases belong to the application
workflow.

## Bootstrap root

`infra/cicd/` is operator-managed. It provisions/protects the versioned state
bucket and the image-publish, plan, and apply OIDC roles. Its Terraform state
is local, not `state/runtime.tfstate`. The local state was reconstructed by
importing 13 configured live resources; a read-only plan then reported no
changes. The policy-publisher role from the old workflow was removed and is
not declared in the current bootstrap configuration.

Never run an unreviewed bootstrap apply. Keep its local state and variables
outside Git and review any role-policy or state-bucket change separately.

## Approval controls

The repository variable `AWS_RELEASE_ENABLED` is a top-level gate. Workflow
conditions alone do not prove that branch protection or environment reviewers
are configured. Verify GitHub branch protection and environment rules before
opening this gate. The user previously deferred main branch protection; its
current GitHub setting has not been re-verified in this documentation update.
