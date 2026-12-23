# Cloud Custodian POC instructions

The controlling implementation document is [the final plan](docs/02_Cloud_Custodian_Implementation_Plan.md).

- Use only the approved existing standalone AWS account in Mumbai (ap-south-1).
- AWS Organizations, organizational units, member accounts, SCPs and multi-account governance are outside this POC. Never introduce them in code, infrastructure, instructions or live tests. Keep the current AWS account plan and credit eligibility.
- Complete local development and offline validation first. Before every AWS deployment, image/policy publication, live test, tag write, schedule activation or cleanup that changes AWS, explain the exact scope, resources/permissions, estimated incremental cost for five days and relevant operational effects. Wait for the user's explicit approval for that operation. A different AWS change needs its own approval.
- All initial scheduling and owner-tag writes are disabled. Runtime code performs inventory, reporting and optionally scoped verified-owner tagging. Runtime roles must lack EC2 stop, terminate, delete-volume, release-address, disassociate-address and delete-tag permissions.
- Policy YAML is maintained in Git and published to private versioned S3 using the release manifest. The scanner runs the approved active release. Routine policy updates use the publisher independently of Terraform/image builds.
- Preserve existing account resources. Never place credentials, real owner maps, recipient lists, Terraform state or plans in source control. Use synthetic inputs for local checks.
