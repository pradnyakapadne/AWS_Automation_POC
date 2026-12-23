# Cloud Custodian POC documentation index

All guides describe the implemented standalone Phase 1 POC in Mumbai, the retained infrastructure and the completed testing/fixture cleanup. Start with the document suited to your role.

**Current status:** functional implementation and testing are complete. CI/CD is developed locally and awaits hosted validation and separately approved AWS setup and verification. Daily scheduled execution is configured and disabled. Automatic owner tagging was successfully tested and then disabled. See [pending operational tasks](12_POC_Completion_Report.md#pending-operational-tasks).

| Guide | Recommended reader | What it covers |
|---|---|---|
| [Quick-start guide](06_Quick_Start_Guide.md) | Cloud learner, resource owner, stakeholder | Basic functionality, interpretation of reports and safe offline example |
| [Implementation and testing guide](07_Implementation_and_Testing_Guide.md) | Developer, IaC engineer, tester | Setup, source, validation, deployment and test sequence |
| [Architecture guide](08_Architecture_Guide.md) | Architect, security reviewer | Components, orchestration, flows, policy versioning, IAM and cost semantics |
| [Operations and policy management guide](09_Operations_and_Policy_Management_Guide.md) | Operator, platform engineer | Manual report execution, policy update/rollback, troubleshooting, controlled operation |
| [Glossary](10_Glossary.md) | Any reader | Definitions of project, AWS and governance terminology |
| [Exhaustive testing report](11_Exhaustive_Testing_Report.md) | QA, reviewer | Actual test cases, outcomes, run metrics, evidence and limitations |
| [POC completion report](12_POC_Completion_Report.md) | Project owner, stakeholder | Final completion checklist, retained infrastructure and cost |
| [Pending operational implementation plan](13_Pending_Operational_Implementation_Plan.md) | Project owner, DevOps engineer | Proposed CI/CD pipeline, daily reporting and scoped owner tagging steps, five-day budget and approval gates |
| [CI/CD local implementation guide](14_CICD_Local_Implementation_Guide.md) | DevOps engineer, reviewer, operator | GitHub Actions workflows, protected environments, OIDC, state migration and approved release process |

## Original design and approval references

- Original specification and supplied DOCX files (retained in the private local workspace)
- [Editable architecture drawing](01_Cloud_Custodian_Architecture.drawio)
- [Final implementation plan](02_Cloud_Custodian_Implementation_Plan.md)
- [Deployment approval sequence and cost estimates](03_Deployment_Approval_Sequence.md)
- [First live test approval](04_First_Live_Test_Approval.md)
- [Targeted fixture testing plan](05_Targeted_Test_Resource_Plan.md)

The final implementation plan and the approved scope restrictions control any conflicting historical source documents. Private deployment evidence and raw reports are stored locally under `build/` and referenced by the testing report; do not commit them to a source repository. The retained POC contains private configuration and evidence, and S3 evidence has a 30-day lifecycle. Historical test and deployment records describe the state at the time of each step. Consult the completion report for final verified disposition.
