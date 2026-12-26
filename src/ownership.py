"""Resolve missing ownership from verified creation events for human review."""
import json
import re
import time
from datetime import datetime, timezone

from botocore.exceptions import ClientError
from c7n.filters.core import ValueFilter
from c7n.utils import jmespath_search

# Exact event and resource identifiers. Reusable names also need creation-time
# evidence. Other creation paths (e.g. restores) remain unresolved.
# (event, service, event ID expression, resource ID expression, creation time)
CREATION = {
    "lambda": ("CreateFunction20150331", "lambda", "requestParameters.functionName", "FunctionName", "LastModified"),
    "log-group": ("CreateLogGroup", "logs", "requestParameters.logGroupName", "logGroupName", "creationTime"),
    "eks-nodegroup": ("CreateNodegroup", "eks", "responseElements.nodegroup.nodegroupArn", "nodegroupArn", "createdAt"),
    "wafv2": ("CreateWebACL", "wafv2", "responseElements.summary.id", "Id", None),
    "apigwv2": ("CreateApi", "apigateway", "responseElements.apiId", "ApiId", "CreatedDate"),
    "vpc": ("CreateVpc", "ec2", "responseElements.vpc.vpcId", "VpcId", None),
    "subnet": ("CreateSubnet", "ec2", "responseElements.subnet.subnetId", "SubnetId", None),
    "security-group": ("CreateSecurityGroup", "ec2", "responseElements.groupId", "GroupId", None),
    "eni": ("CreateNetworkInterface", "ec2", "responseElements.networkInterface.networkInterfaceId", "NetworkInterfaceId", None),
    "nat-gateway": ("CreateNatGateway", "ec2", "responseElements.natGateway.natGatewayId", "NatGatewayId", None),
    "internet-gateway": ("CreateInternetGateway", "ec2", "responseElements.internetGateway.internetGatewayId", "InternetGatewayId", None),
    "route-table": ("CreateRouteTable", "ec2", "responseElements.routeTable.routeTableId", "RouteTableId", None),
    "secrets-manager": ("CreateSecret", "secretsmanager", "responseElements.arn", "ARN", None),
    "ecr": ("CreateRepository", "ecr", "responseElements.repository.repositoryArn", "repositoryArn", "createdAt"),
    "s3": ("CreateBucket", "s3", "requestParameters.bucketName", "Name", "CreationDate"),
    "distribution": ("CreateDistribution", "cloudfront", "responseElements.distribution.id", "Id", None),
    "hostedzone": ("CreateHostedZone", "route53", "responseElements.hostedZone.id", "Id", None),
    "rest-api": ("CreateRestApi", "apigateway", "responseElements.id", "id", "createdDate"),
    "ec2": ("RunInstances", "ec2", "responseElements.instancesSet.items[].instanceId", "InstanceId", None),
    "ebs": ("CreateVolume", "ec2", "responseElements.volumeId", "VolumeId", None),
    "ebs-snapshot": ("CreateSnapshot", "ec2", "responseElements.snapshotId", "SnapshotId", None),
    "elastic-ip": ("AllocateAddress", "ec2", "responseElements.allocationId", "AllocationId", None),
    "eks": ("CreateCluster", "eks", "responseElements.cluster.arn", "arn", "createdAt"),
    "ecs-service": ("CreateService", "ecs", "responseElements.service.serviceArn", "serviceArn", "createdAt"),
    "ecs-task": ("RunTask", "ecs", "responseElements.tasks[].taskArn", "taskArn", None),
    "ecs-task-definition": ("RegisterTaskDefinition", "ecs", "responseElements.taskDefinition.taskDefinitionArn", "taskDefinitionArn", None),
    "rds": ("CreateDBInstance", "rds", "requestParameters.dBInstanceIdentifier", "DBInstanceIdentifier", "InstanceCreateTime"),
    "rds-cluster": ("CreateDBCluster", "rds", "requestParameters.dBClusterIdentifier", "DBClusterIdentifier", "ClusterCreateTime"),
    "dynamodb-table": ("CreateTable", "dynamodb", "requestParameters.tableName", "TableName", "CreationDateTime"),
    "elb": ("CreateLoadBalancer", "elasticloadbalancing", "requestParameters.loadBalancerName", "LoadBalancerName", "CreatedTime"),
    "app-elb": ("CreateLoadBalancer", "elasticloadbalancing", "responseElements.loadBalancers[].loadBalancerArn", "LoadBalancerArn", None),
    "app-elb-target-group": ("CreateTargetGroup", "elasticloadbalancing", "responseElements.targetGroups[].targetGroupArn", "TargetGroupArn", None),
}

OPTIONAL_TAGS = {"ec2", "ebs", "ebs-snapshot", "elastic-ip", "eks", "eks-nodegroup"}


def error_code(exc):
    return exc.response.get("Error", {}).get("Code", "ClientError") if isinstance(exc, ClientError) else type(exc).__name__


def tag_value(resource, key):
    return ValueFilter({"key": f"tag:{key}", "value": "present"}).get_resource_value(f"tag:{key}", resource)


def missing(value):
    return value is None or (isinstance(value, str) and not value.strip())


def tag_readable(kind, resource):
    # Some native service responses omit the Tags member when no tags exist.
    # For other types do not infer missing ownership from unavailable tags.
    return ("Tags" in resource or "tags" in resource or kind in OPTIONAL_TAGS) and not resource.get("c7n:DeniedMethods")


def utc(value):
    if isinstance(value, (int, float)) and value > 100000000000:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc)
    return None


def matched_event(event, specification, resource, account, region, now):
    """Match exact successful same-account creation, including temporal evidence for reused names."""
    name, service, event_path, resource_path, date_field = specification
    if (event.get("eventName") != name or event.get("eventSource") != f"{service}.amazonaws.com"
            or event.get("recipientAccountId") != account or event.get("awsRegion") != region
            or event.get("errorCode") or event.get("errorMessage") or not event.get("eventID")):
        return False
    identities = (event["creation_ids"][event_path] if "creation_ids" in event
                  else jmespath_search(event_path, event))
    identifier = jmespath_search(resource_path, resource)
    if not identifier or identifier not in (identities if isinstance(identities, list) else [identities]):
        return False
    occurred = utc(event.get("eventTime"))
    if not occurred or occurred > now:
        return False
    if date_field:
        created = utc(resource.get(date_field))
        if not created or abs((created - occurred).total_seconds()) > 900:
            return False
    return True


def creation_events(client, event_name, deadline, cache, throttle):
    """Cache complete bounded lookups per event name for this invocation only."""
    key = (client.meta.region_name, event_name)
    if key in cache:
        return cache[key]
    events, token = [], None
    try:
        for _ in range(12):
            if time.monotonic() + 15 >= deadline:
                break
            time.sleep(max(0, 0.55 - (time.monotonic() - throttle[0])))
            throttle[0] = time.monotonic()
            args = {"LookupAttributes": [{"AttributeKey": "EventName", "AttributeValue": event_name}], "MaxResults": 50}
            if token:
                args["NextToken"] = token
            page = client.lookup_events(**args)
            for item in page.get("Events", []):
                event = json.loads(item["CloudTrailEvent"])
                # Cache only attribution evidence. Creation payloads can contain client data.
                compact = {field: event[field] for field in (
                    "eventName", "eventSource", "recipientAccountId", "awsRegion", "errorCode",
                    "errorMessage", "eventID", "eventTime", "userIdentity", "invokedBy",
                    "userAgent", "sessionCredentialFromConsole") if field in event}
                compact["creation_ids"] = {spec[2]: jmespath_search(spec[2], event)
                                           for spec in CREATION.values() if spec[0] == event_name}
                events.append(compact)
            token = page.get("NextToken")
            if not token:
                cache[key] = (events, None)
                return cache[key]
    except Exception as exc:
        cache[key] = ([], f"lookup-{error_code(exc)}")
        return cache[key]
    cache[key] = ([], "lookup-runtime-or-page-budget")
    return cache[key]

def iac_method(resource):
    if any(tag_value(resource, f"aws:cloudformation:{key}") for key in ("stack-id", "stack-name", "logical-id")):
        return "CloudFormation"
    for key in ("managed_by", "managed-by", "ManagedBy", "managedBy"):
        marker = str(tag_value(resource, key) or "").lower()
        if marker in ("terraform", "cloudformation", "cdk", "pulumi", "opentofu"):
            return "IaC detected"
    return None


def session_email(event, account, domains):
    """Check both the issuing Identity Center role and its STS session."""
    identity = event.get("userIdentity") or {}
    issuer = identity.get("sessionContext", {}).get("sessionIssuer", {})
    role = issuer.get("userName", "")
    if (identity.get("type") != "AssumedRole" or identity.get("accountId") != account
            or issuer.get("type") != "Role" or issuer.get("accountId") != account
            or not re.fullmatch(r"AWSReservedSSO_[\w+=,.@-]+_[a-fA-F0-9]{16}", role)
            or not re.fullmatch(rf"arn:aws:iam::{account}:role/aws-reserved/sso\.amazonaws\.com/(?:[a-z0-9-]+/)?{re.escape(role)}",
                                issuer.get("arn", ""))):
        return None
    prefix = f"arn:aws:sts::{account}:assumed-role/{role}/"
    arn = identity.get("arn", "")
    if not arn.startswith(prefix):
        return None
    email = arn[len(prefix):]
    if issuer.get("principalId") and identity.get("principalId") != f"{issuer['principalId']}:{email}":
        return None
    if not re.fullmatch(r"[a-zA-Z0-9_+=-]+(?:\.[a-zA-Z0-9_+=-]+)*@[a-zA-Z0-9.-]+", email):
        return None
    local, domain = email.split("@")
    if f"@{domain.lower()}" in domains:
        return f"{local}@{domain.lower()}"
    return None


def resolve_creator(kind, resource, account, domains, trail, deadline, cache, throttle, now):
    marker = iac_method(resource)
    if marker:
        return marker, "Update the owner in the deployment code."
    spec = CREATION.get(kind)
    if not spec:
        return "Unknown", "Creation lookup unavailable for this type. Confirm the managing team."
    events, error = creation_events(trail, spec[0], deadline, cache, throttle)
    if error:
        return "Unknown", error
    matches = {e["eventID"]: e for e in events if matched_event(
        e, spec, resource, account, trail.meta.region_name, now)}
    if len(matches) != 1:
        return "Unknown", "No unique creation event. Confirm who manages it."
    event = next(iter(matches.values()))
    identity = event.get("userIdentity") or {}
    agent = str(event.get("userAgent", "")).lower()
    caller = str(identity.get("invokedBy", "")).lower()
    if "cloudformation" in caller or "cloudformation" in agent:
        return "CloudFormation", "Update the stack template."
    if "terraform" in agent or "opentofu" in agent:
        return "Terraform / OpenTofu", "Update the module that manages this resource."
    if any(tool in agent for tool in ("pulumi", "aws-cdk", "crossplane")):
        return "IaC detected", "Update the deployment code."
    if caller or identity.get("type") == "AWSService":
        return "Service / automation", "Review the service or deployment workflow."
    email = session_email(event, account, domains)
    if not email:
        return "Unknown", "Verify creator identity and management method."
    console = event.get("sessionCredentialFromConsole")
    if console in ("true", True) and agent.startswith("mozilla/"):
        return "Likely console (SSO)", f"Confirm management before using {email}."
    return "SSO / method unknown", "Check whether a deployment tool used this session."
