"""Scoped owner-tag writes using the Custodian tag action."""
import logging

from c7n import schema
from c7n.resources import load_resources

from src.scanner.inventory import collection, TYPES
from src.scanner.records import owner_status, tags
from src.shared.runtime import error_code


def describe(client, kind, resource_id):
    if kind == "EC2":
        response = client.describe_instances(InstanceIds=[resource_id])
        return next(i for reservation in response["Reservations"] for i in reservation["Instances"]
                    if i["InstanceId"] == resource_id)
    if kind == "EBS":
        return client.describe_volumes(VolumeIds=[resource_id])["Volumes"][0]
    return client.describe_addresses(AllocationIds=[resource_id])["Addresses"][0]


def apply_owner(row, client, settings, directory, enabled, allowlist, scope="explicit"):
    proposal = row.get("proposed_owner")
    if not proposal:
        return
    if not enabled:
        row.update(tag_action="skipped", tag_reason="writes-disabled")
        return
    if scope not in {"explicit", "account"} or (scope == "explicit" and row.get("poc_id") != settings.poc):
        row.update(tag_action="skipped", tag_reason="outside-write-scope")
        return
    if scope == "account" and row.get("owner") not in (None, ""):
        row.update(tag_action="skipped", tag_reason="owner-value-not-empty")
        return
    kind, resource_id = row["resource_type"], row["resource_id"]
    resource, (_, id_key) = next((k, v) for k, v in TYPES.items() if v[0] == kind)
    try:
        load_resources([resource])
        filters = [{id_key: resource_id}]
        if scope == "explicit":
            filters.append({"tag:poc_id": settings.poc})
        policy_data = {"name": "guarded-owner-tag", "resource": resource, "filters": filters + [
            {"or": [{"tag:owner": "absent"}, {"tag:owner": ""},
                    {"type": "value", "key": "tag:owner", "op": "regex", "value": r"^\s*$"}]}
        ], "actions": [{"type": "tag", "key": "owner", "value": proposal}]}
        if schema.validate({"policies": [policy_data]}):
            raise ValueError("Generated tag policy validation failed")
        policy = list(collection([policy_data], settings, directory))[0]
        policy.validate()
        # The policy action receives only the exact freshly observed resource.
        fresh = describe(client, kind, resource_id)
        current_tags = tags(fresh)
        state = fresh.get("State")
        if isinstance(state, dict):
            state = state.get("Name")
        if (fresh.get(id_key) != resource_id or (scope == "explicit" and current_tags.get("poc_id") != settings.poc)
                or (scope == "account" and current_tags.get("owner") not in (None, ""))
                or owner_status(current_tags.get("owner"), allowlist)[0] != "missing"
                or state in {"terminated", "shutting-down", "deleting", "deleted"}):
            row.update(tag_action="skipped", tag_reason="resource-changed")
            return
        # Custodian's tag action logs tag payloads on API failure. Suppress
        # those library messages while executing and record only sanitized
        # status and verification results in our private evidence.
        previous_level = logging.root.manager.disable
        try:
            logging.disable(logging.CRITICAL)
            for action in policy.resource_manager.actions:
                action.process([fresh])
        finally:
            logging.disable(previous_level)
        verified = tags(describe(client, kind, resource_id))
        if verified.get("owner") != proposal:
            row.update(tag_action="error", tag_reason="post-write-verification-failed")
            return
        row.update(tag_action="applied", tag_reason="verified", owner_before=row["owner"],
                   owner_status_before=row["owner_status"], owner=proposal, owner_status="valid")
        # Preserve the original ownership finding for the report.
    except Exception as exc:
        row.update(tag_action="error", tag_reason=error_code(exc))
