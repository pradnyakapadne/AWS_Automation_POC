# Glossary

| Term | Meaning in this POC |
|---|---|
| Approved creator | IAM user whose exact successful creation event is verified and whose ARN is explicitly mapped to an approved email |
| Auto-tag | Optional native Custodian tag action for a missing/empty ownership value; it requires both application and infrastructure gates |
| AWS release gate | Repository variable `AWS_RELEASE_ENABLED` that must be `true` before protected workflow jobs can access AWS |
| CloudTrail creation evidence | A successful, same-account, same-region CloudTrail event matched to a resource identifier and, where available, creation timestamp |
| Custodian manager | Cloud Custodian native resource manager used to enumerate and tag a supported AWS resource type |
| Digest | Immutable `sha256` content identifier for an ECR image |
| Global resource | Resource whose ARN is global; eligible global services are queried only for those resources |
| IaC conflict | Resource has Terraform or CloudFormation ownership evidence; the scanner reports it for review rather than overwriting it |
| Partial scan | Scan with failed/partial/unscanned types, uncertain inventory, unresolved runtime budget, or tag failures |
| Protected environment | GitHub Actions environment used for reviewer approval and OIDC role trust |
| Release ID | Runtime-generated UTC-date/GitHub-run/attempt identifier for tracing a workflow run |
| Runtime state | Terraform state at `state/runtime.tfstate`, holding the retained scanner, ECR, and schedule resources |
| S3 lockfile | S3 object used by Terraform backend locking for the runtime state |
| Unsupported type | A resource type that this pinned Custodian version cannot safely enumerate/tag as required; it is reported, not silently omitted |
| Verified owner | Approved email mapped from the exact creator identity; it is not guessed from role session names |
