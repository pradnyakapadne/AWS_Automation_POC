# Cloud Custodian POC instructions

The approved simplified implementation is described in [README.md](README.md). The existing `docs/` directory is historical and must remain unchanged.

- Use only the approved existing standalone AWS account. Regional discovery and writes are restricted to Mumbai (ap-south-1); eligible global-service endpoints are allowed only for global resources.
- AWS Organizations, organizational units, member accounts, SCPs and multi-account governance are outside this POC. Never introduce them in code, infrastructure, instructions or live tests. Keep the current AWS account plan and credit eligibility.
- Complete local development and offline validation first. Before every AWS deployment, image/policy publication, live test, tag write, schedule activation or cleanup that changes AWS, explain the exact scope, resources/permissions, estimated incremental cost for five days and relevant operational effects. Wait for the user's explicit approval for that operation. A different AWS change needs its own approval.
- All initial scheduling and owner-tag permissions are disabled. Scan only EC2, EBS, EIP, EKS, ECS, S3, RDS, DynamoDB and ELB supported primary types and practical variants. Runtime roles may only discover, report and write approved creator-based tags through reviewed tag-only actions. Preserve other resource and tag values.
- Configuration and native Custodian policy definitions are packaged in the immutable application image. Separate GitHub workflows manage Terraform and application releases using OIDC. No application report storage, Step Functions, DynamoDB locking, pricing data or dedicated local test framework.
- Preserve existing account resources. Never place credentials, real owner maps, recipient lists, Terraform state or plans in source control. Use synthetic inputs for local checks.
