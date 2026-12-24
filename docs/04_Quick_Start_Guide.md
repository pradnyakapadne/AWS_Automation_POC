# Quick-start guide

## Prerequisites

- Docker Desktop with Linux/amd64 build support.
- Terraform 1.15.6 for infrastructure validation.
- Python 3.12 for parity with application CI, if validating outside Docker.
- AWS credentials only for explicitly approved read-only checks or approved
  operations. Offline validation does not require an AWS profile.

## Offline application checks

From the repository root in PowerShell:

```powershell
docker build --platform linux/amd64 --provenance=false -t cloud-custodian-poc:local .
docker run --rm --network none --entrypoint python cloud-custodian-poc:local -c "from src.handler import validate; print(len(validate()), 'resource policies validated')"
```

The first command builds the same platform used by Lambda. The second validates
the configured native Custodian policies without AWS access.

## Offline Terraform checks

```powershell
terraform fmt -check -recursive infra
terraform -chdir=infra init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra validate
terraform -chdir=infra/cicd init -backend=false -input=false -lockfile=readonly
terraform -chdir=infra/cicd validate
```

`init -backend=false` validates local configuration without connecting to the
S3 backend. Terraform may download the provider if its local cache is absent.
Do not use local `apply` as a substitute for the protected hosted workflow.

## Configuration edits

`config.yml` must contain exactly the `coverage`, `compliance`, and `report`
sections. `coverage.mode` is `all` or `selected`; `exclude` takes precedence.
Unknown and duplicate types are rejected. `auto_tag` is not an AWS permission:
the Terraform `enable_owner_tag_write` flag is a separate authorization gate.

Do not add real identity mappings, account credentials, sender/recipient values,
Terraform state, or plans to Git. Deployment configuration is private and is
retrieved by the protected infrastructure workflow.

## Release entry point

1. Open a reviewed pull request and let both offline workflow validations
   complete.
2. Confirm the release gate and protected GitHub environments are configured.
3. Use `application.yml` on `main` to publish an immutable image and record its
   digest.
4. Separately dispatch deployment with the reviewed digest.
5. Use `infrastructure.yml` only for reviewed Terraform changes. Inspect the
   exact saved plan before approving apply.

Every publication, deployment, infrastructure apply, and live invocation
requires its own approval. For exact dispatch inputs and review gates, see
[Workflows and CI/CD](05_Workflows_and_CI-CD.md).
