"""Resolve missing ownership from verified creation events and apply native tags."""
import json
import time
from datetime import datetime, timezone

from botocore.exceptions import ClientError
from c7n.filters.core import ValueFilter
from c7n.utils import jmespath_search

# Exact event and resource identifiers. Reusable names also need creation-time
# evidence. Other creation paths (e.g. restores) remain unresolved.
# (event, service, event ID expression, resource ID expression, creation time)
CREATION = {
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

CREATOR_KEYS = {"owner", "CreatedBy"}
REGION = "ap-south-1"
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
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc)
    return None


def matched_event(event, specification, resource, account, now):
    """Match exact successful same-account creation, including temporal evidence for reused names."""
    name, service, event_path, resource_path, date_field = specification
    if (event.get("eventName") != name or event.get("eventSource") != f"{service}.amazonaws.com"
            or event.get("recipientAccountId") != account or event.get("awsRegion") != REGION
            or event.get("errorCode") or event.get("errorMessage") or not event.get("eventID")):
        return False
    identities = jmespath_search(event_path, event)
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
    if event_name in cache:
        return cache[event_name]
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
            events.extend(json.loads(e["CloudTrailEvent"]) for e in page.get("Events", []))
            token = page.get("NextToken")
            if not token:
                cache[event_name] = (events, None)
                return cache[event_name]
    except Exception as exc:
        cache[event_name] = ([], f"lookup-{error_code(exc)}")
        return cache[event_name]
    cache[event_name] = ([], "lookup-runtime-or-page-budget")
    return cache[event_name]


def resolve_creator(kind, resource, account, identity_map, trail, deadline, cache, throttle, now):
    specification = CREATION.get(kind)
    if not specification:
        return None, "creation-event-not-reviewed"
    events, error = creation_events(trail, specification[0], deadline, cache, throttle)
    if error:
        return None, error
    matches = {e["eventID"]: e for e in events if matched_event(e, specification, resource, account, now)}
    if len(matches) != 1:
        return None, "creation-unknown" if not matches else "creation-ambiguous"
    identity = next(iter(matches.values())).get("userIdentity") or {}
    principal = identity.get("arn", "")
    # IAM users with an explicitly approved mapping are reliable in this POC.
    # Shared roles, service principals and inferred session names are unresolved.
    if (identity.get("type") != "IAMUser" or identity.get("accountId") != account
            or not principal.startswith(f"arn:aws:iam::{account}:user/")):
        return None, "creator-not-reliable"
    owner = identity_map.get(principal)
    return (owner, "verified-creator") if owner else (None, "creator-unmapped")


def iac_conflict(resource):
    return (str(tag_value(resource, "managed_by") or "").lower() == "terraform"
            or bool(tag_value(resource, "aws:cloudformation:stack-id")))


def apply_owner(kind, manager, resource_id, resource, key, email, can_write, account):
    """Re-read, apply a single native tag, and verify the actual result."""
    if not can_write:
        return "unresolved", "writes-disabled"
    if iac_conflict(resource):
        return "unresolved", "iac-ownership-review"
    if tag_value(resource, key) not in (None, ""):
        return "unresolved", "whitespace-owner-review"
    try:
        current = manager.get_resources([resource_id], cache=False)
        if len(current) != 1 or manager.get_arns(current) != manager.get_arns([resource]):
            return "unresolved", "resource-changed"
        fresh = current[0]
        date_field = CREATION[kind][4]
        if date_field and (not utc(resource.get(date_field)) or utc(fresh.get(date_field)) != utc(resource.get(date_field))):
            return "unresolved", "resource-changed"
        if kind == "ebs-snapshot" and fresh.get("OwnerId") != account:
            return "unresolved", "resource-scope-unknown"
        arns = manager.get_arns(current)
        if not arns or not all(arn.split(":", 5)[3:5] == [REGION, account] for arn in arns):
            return "unresolved", "resource-scope-unknown"
        if not tag_readable(kind, fresh):
            return "unresolved", "fresh-tags-unknown"
        state = fresh.get("State")
        if isinstance(state, dict):
            state = state.get("Name")
        if str(state).lower() in {"terminated", "shutting-down", "deleting", "deleted"}:
            return "unresolved", "resource-changed"
        if tag_value(fresh, key) not in (None, "") or iac_conflict(fresh):
            return "unresolved", "resource-changed"
        # Some native actions skip resources or return partial failures. Verify
        # via the source, bypassing the query cache, before claiming success.
        action = manager.action_registry["tag"]({"type": "tag", "key": key, "value": email}, manager)
        action.validate()
        action.process([fresh])
        verified = manager.get_resources([resource_id], cache=False)
        if (len(verified) == 1 and manager.get_arns(verified) == arns
                and (not date_field or utc(verified[0].get(date_field)) == utc(resource.get(date_field)))
                and tag_readable(kind, verified[0]) and tag_value(verified[0], key) == email):
            return "auto-tagged", "verified"
        return "tag-failed", "post-write-unverified"
    except Exception as exc:
        return "tag-failed", error_code(exc)
