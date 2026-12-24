# Current Cloud Custodian POC documentation

These guides describe the simplified implementation in the repository and
are the current operating references. The previous historical documentation
archive is kept separately by the repository owner.

| Guide | What it covers |
|---|---|
| [Governance and scope](01_Governance_and_Scope.md) | Account/region boundaries, approval gates, data handling, and IAM controls |
| [Architecture](02_Architecture_Guide.md) | Runtime components, resource coverage, ownership decisions, and limitations |
| [Repository guide](03_Repository_Guide.md) | Source tree and the purpose of each important file |
| [Quick start](04_Quick_Start_Guide.md) | Offline build, validation, and safe path to an approved release |
| [Workflows and CI/CD](05_Workflows_and_CI-CD.md) | GitHub triggers, OIDC roles, environments, image releases, and Terraform plans |
| [Operations](06_Operations_Guide.md) | Current controls, monitoring, tagging, schedule, and recovery procedures |
| [Glossary](07_Glossary.md) | POC-specific terms |
| [Consolidated testing report](08_Consolidated_Testing_Report.md) | Current CI checks, state recovery validation, AWS verification, and evidence limits |
| [POC status and completion report](09_POC_Status_and_Completion_Report.md) | Delivered scope, current AWS disposition, and remaining operational gates |

The [architecture diagram](Cloud_Custodian_POC_Architecture.drawio) has separate
runtime and deployment pages.

## Current-documentation rules

- Use synthetic values in examples. Never add account credentials, actual
  owner-to-email mappings, recipient lists, private variables, Terraform state,
  or plans to source control.
- An AWS change, publication, live test, tag write, or schedule activation
  requires its own reviewed scope and explicit approval.
- The implementation is intentionally single-account and single-region for
  regional workloads. Do not extend the scope through documentation examples.
- Historical test and deployment evidence may have been retained outside this
  checkout. The testing report distinguishes retained facts from artifacts
  that are no longer present locally.
