# Architecture guide

## Overview

The runtime is one container-image Lambda containing Cloud Custodian. An
existing EventBridge Scheduler rule targets it directly. The Lambda discovers
the approved resources, evaluates ownership, optionally applies an eligible
tag, creates one bounded plain-text report, sends it through SES, and writes
execution logs to CloudWatch Logs.

![Runtime and deployment architecture](Cloud_Custodian_POC_Architecture.drawio)

Open the draw.io file in diagrams.net for the editable runtime and deployment
diagrams.

## Runtime sequence

1. EventBridge Scheduler can invoke `custodian-poc-scanner` at 17:30
   `Asia/Kolkata`; the existing schedule is currently disabled.
2. The Lambda validates the account and region boundary, configuration, email
   shape, and approved identity-map shape.
3. Cloud Custodian native resource managers enumerate eligible resources.
   Regional resources are restricted to `ap-south-1`; global resources are
   checked against their global ARN/account scope.
4. The application reports ownership and a resource-specific operational
   status. It does not infer health where the service response cannot support
   that conclusion.
5. For a missing/empty owner, bounded CloudTrail lookup may resolve an exact
   successful creation event. An approved IAM-user mapping is required before
   considering a tag write.
6. A tag is written only when both application and infrastructure write gates
   are enabled. The resource is re-read before the native Custodian tag action
   and the result is checked afterward.
7. The Lambda sends a single SES email and logs summary status to CloudWatch.

The report identifies complete, partial, failed, unsupported, and unscanned
coverage. It reserves runtime for delivery, bounds detail size, and marks
truncation. A partial scan is not presented as a complete success.

## Resource scope

| Service family | Supported managers |
|---|---|
| EC2 | `ec2` |
| EBS | `ebs`, `ebs-snapshot` (owned snapshots only) |
| Elastic IP | `elastic-ip` (`network-addr` is an accepted alias) |
| EKS | `eks`, `eks-nodegroup` |
| ECS | `ecs`, `ecs-service`, `ecs-task`, `ecs-task-definition`, `ecs-container-instance` |
| S3 | `s3` (Mumbai general-purpose buckets) |
| RDS | `rds`, `rds-cluster`, `rds-snapshot`, `rds-cluster-snapshot`, `rds-proxy`, `rds-global-cluster`, `rds-param-group`, `rds-cluster-param-group`, `rds-subnet-group`, `rds-subscription`, `rds-reserved`, `rds-db-shard-group` |
| DynamoDB | `dynamodb-table` |
| ELB | `elb`, `app-elb`, `app-elb-target-group` |

The application explicitly reports `dynamodb-backup`, `s3-directory`,
`eks-addon`, and `eks-fargate-profile` as unsupported with the pinned Custodian
version. Global RDS clusters are inventoried once and report-only. Other
resource types and workload regions are not configurable additions.

## Ownership resolution and safe writes

The reviewed creation-event map is in `src/ownership.py`. It covers selected
EC2, EBS, Elastic IP, EKS, ECS, RDS, DynamoDB, and ELB create operations. It
does not claim complete creation coverage for all supported report types.
CloudTrail Event History covers at most 90 days; bounded pages, throttling,
ambiguous names, unsupported event shapes, and missing events can leave an
owner unresolved.

Writes are report-only when a type has no reviewed creation event, the native
tag action is unsafe, tag inspection is unavailable, inventory was partial,
or runtime is low. In particular, S3 whole-tag-set semantics, ECS reusable
identifiers, EKS node groups, and RDS auxiliary resources require conservative
handling. See `src/handler.py` and `src/ownership.py` for the implementation.

## Operational limits

- Lambda timeout: 900 seconds; memory: 1024 MB.
- The code reserves runtime for report delivery and stops starting new work as
  the deadline approaches. Custodian pagination can still consume time.
- Reserved concurrency is not configured because the account quota is 10.
- Asynchronous Lambda retries are bounded. An uncertain SES response can still
  result in duplicate email because the application has no persistent delivery
  ledger.
- SES is in sandbox; sending is limited to verified identities/recipients.
- CloudWatch Logs is the operational record. There is no report bucket,
  Step Functions workflow, DynamoDB delivery/lock table, or pricing system.

## Deployment/state architecture

The runtime Terraform root is `infra/` and manages the existing scanner,
repository, scheduler, and supporting resources against
`state/runtime.tfstate`. Private runtime variables are retrieved from the
versioned state bucket. Plan objects are stored under `plans/runtime/` with
version IDs and digests.

`infra/cicd/` is a separate operator-managed bootstrap root for the state
bucket and GitHub OIDC roles. Its local state was reconstructed by importing
the configured live resources; it is not the runtime state and must not be
committed.
