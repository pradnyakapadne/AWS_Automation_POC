"""One scheduled Cloud Custodian scan, safe owner tagging and SES report."""
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import boto3
import yaml
from botocore.config import Config as SDKConfig
from c7n import schema
from c7n.config import Config
from c7n.credentials import SessionFactory
from c7n.policy import PolicyCollection
from c7n.resources import load_resources
from c7n.resources.ecs import ecs_taggable
from c7n.utils import jmespath_search

from src.ownership import CREATION, CREATOR_KEYS, REGION, apply_owner, error_code, missing, resolve_creator, tag_readable, tag_value
from src.report import render, state

LOG = logging.getLogger(__name__)
CONFIG = Path(__file__).resolve().parent.parent / "config.yml"
SDK = SDKConfig(retries={"mode": "standard", "total_max_attempts": 2}, connect_timeout=5, read_timeout=15)
EMAIL = re.compile(r"^[^@\s{}]+@[^@\s{}]+\.[^@\s{}]+$")

# Explicit scope derived from the installed AWS managers. A change to this set
# requires a review of corresponding discovery/ownership permissions.
TYPES = (
    "ec2", "ebs", "ebs-snapshot", "elastic-ip", "eks", "eks-nodegroup",
    "ecs", "ecs-service", "ecs-task", "ecs-task-definition", "ecs-container-instance",
    "s3", "rds", "rds-cluster", "rds-snapshot", "rds-cluster-snapshot", "rds-proxy",
    "rds-global-cluster", "rds-param-group", "rds-cluster-param-group", "rds-subnet-group",
    "rds-subscription", "rds-reserved", "rds-db-shard-group", "dynamodb-table",
    "elb", "app-elb", "app-elb-target-group",
)
UNSUPPORTED = {
    "dynamodb-backup": "native tag inspection unavailable",
    "s3-directory": "native tag inspection unavailable",
    "eks-addon": "no native resource manager in pinned version",
    "eks-fargate-profile": "no native resource manager in pinned version",
}
ALIASES = {"network-addr": "elastic-ip"}


class ConfigLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate configuration key")
        return super().construct_mapping(node, deep=deep)


def load_config(path=CONFIG):
    data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=ConfigLoader)
    if not isinstance(data, dict) or set(data) != {"coverage", "compliance", "report"}:
        raise ValueError("Expected coverage, compliance and report sections")
    coverage, compliance, report = (data[k] for k in ("coverage", "compliance", "report"))
    if not all(isinstance(section, dict) for section in (coverage, compliance, report)):
        raise ValueError("Invalid configuration sections")
    if set(coverage) != {"mode", "include", "exclude"} or coverage["mode"] not in ("all", "selected"):
        raise ValueError("Invalid coverage mode or fields")
    for field in ("include", "exclude"):
        names = coverage[field]
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ValueError(f"coverage.{field} must be a list of resource types")
        normalized = [ALIASES.get(n.removeprefix("aws."), n.removeprefix("aws.")) for n in names]
        if any(n not in TYPES and n not in UNSUPPORTED for n in normalized):
            raise ValueError(f"Unsupported scope in coverage.{field}")
        if len(set(normalized)) != len(normalized):
            raise ValueError(f"Duplicate resource type in coverage.{field}")
        coverage[field] = normalized
    if (coverage["mode"] == "all" and coverage["include"]) or (coverage["mode"] == "selected" and not coverage["include"]):
        raise ValueError("Include is required only in selected mode")
    if set(compliance) != {"tag_key", "auto_tag"} or type(compliance["auto_tag"]) is not bool:
        raise ValueError("Invalid compliance settings")
    key = compliance["tag_key"]
    if not isinstance(key, str) or not key.strip() or len(key) > 128 or key.lower().startswith("aws:"):
        raise ValueError("Invalid tag key")
    if compliance["auto_tag"] and key not in CREATOR_KEYS:
        raise ValueError("Auto-tag requires an approved creator-based key")
    if set(report) != {"include_compliance", "include_running_resources"} or any(type(v) is not bool for v in report.values()):
        raise ValueError("Invalid report settings")
    return data


def selected_types(config):
    coverage = config["coverage"]
    selected = set(TYPES) | set(UNSUPPORTED) if coverage["mode"] == "all" else set(coverage["include"])
    selected -= set(coverage["exclude"])
    if not selected:
        raise ValueError("No resource types selected")
    return [kind for kind in (*TYPES, *UNSUPPORTED) if kind in selected]


def manager_for(kind, account, action=None):
    definition = {"name": f"poc-{kind}", "resource": f"aws.{kind}"}
    if kind == "s3":
        definition["query"] = [{"augment-keys": "none"}]
    if action:
        definition["actions"] = [action]
    options = Config.empty(region=REGION, account_id=account, cache="memory", cache_period=0, metrics_enabled=False)
    factory = SessionFactory(REGION)
    # Set standard SDK retries and bounded connection/read timeouts for native
    # Custodian clients. Its own underlying pagination may still consume time.
    def configure(session):
        session._session.set_default_client_config(SDK)
        # ECS describes and universal tagging may return per-item failures
        # in a successful HTTP response. Capture only the fact, never payloads.
        def check_response(parsed, **kwargs):
            if isinstance(parsed, dict) and (parsed.get("failures") or parsed.get("FailedResourcesMap")):
                logging.getLogger("custodian").warning("API returned partial failures")
        session.events.register("after-call.*.*", check_response)
    factory.set_subscribers([configure])
    payload = {"policies": [definition]}
    if schema.validate(payload):
        raise ValueError(f"Custodian policy schema rejected {kind}")
    policy = next(iter(PolicyCollection.from_data(payload, options, session_factory=factory)))
    policy.validate()
    return policy.resource_manager


def validate(path=CONFIG):
    """Offline entry point used by CI; no AWS sessions or resources invoked."""
    config = load_config(path)
    kinds = [k for k in selected_types(config) if k in TYPES]
    load_resources([f"aws.{kind}" for kind in kinds])
    for kind in kinds:
        manager_for(kind, "123456789012")
        if kind in CREATION:
            manager_for(kind, "123456789012", {"type": "tag", "key": "owner", "value": "synthetic@example.invalid"})
    return kinds


class Warnings(logging.Handler):
    """Custodian may swallow augmentation errors; count warnings without leaking payloads."""
    def __init__(self):
        super().__init__(logging.WARNING)
        self.count = 0

    def emit(self, record):
        self.count += 1


@contextmanager
def custodian_warnings():
    handler = Warnings()
    loggers = [logging.getLogger(name) for name in ("custodian", "c7n")]
    for logger in loggers:
        logger.addHandler(handler)
    previous = [(logger.propagate, logger.level) for logger in loggers]
    try:
        for logger in loggers:
            logger.propagate = False
            logger.setLevel(logging.WARNING)
        yield handler
    finally:
        for logger, (propagate, level) in zip(loggers, previous):
            logger.removeHandler(handler)
            logger.propagate = propagate
            logger.setLevel(level)


def in_scope(kind, resource, manager, account):
    if kind == "ec2" and resource.get("State", {}).get("Name") == "terminated":
        return False
    if kind == "ebs-snapshot" and resource.get("OwnerId") != account:
        return False
    if kind == "s3":
        # S3's native manager otherwise lists all account buckets and may
        # augment them via other regional endpoints. Query restricts listing.
        location = resource.get("BucketRegion") or (resource.get("Location") or {}).get("LocationConstraint")
        if not location:
            raise ValueError("Bucket region unknown")
        return location == REGION
    if manager.get_model().global_resource:
        arns = manager.get_arns([resource])
        if not arns:
            raise ValueError("Global resource scope unknown")
        return all(a.split(":", 5)[3:5] == ["", account] for a in arns)
    if not manager.has_arn():
        return True  # Regional, account-scoped service enumeration.
    arns = manager.get_arns([resource])
    if not arns:
        raise ValueError("Regional resource scope unknown")
    return all(a.split(":", 5)[3:5] == [REGION, account] for a in arns)


def row_for(kind, resource, manager, key):
    identifier = jmespath_search(manager.get_model().id, resource)
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Missing resource identifier")
    owner = tag_value(resource, key)
    readable = tag_readable(kind, resource)
    if not readable or (owner is not None and not isinstance(owner, str)):
        status = "unknown"
    else:
        status = "missing" if missing(owner) else "compliant"
    return {"kind": kind, "id": identifier, "region": "global" if manager.get_model().global_resource else REGION,
            "owner": owner, "initial": status, "final": status, "result": "unresolved" if status == "missing" else "unchanged",
            "reason": "owner-missing" if status == "missing" else "tag-inspection-unknown" if status == "unknown" else "existing-owner",
            "state": state(kind, resource)}


def scan(config, account, session, writes_enabled, identity_map, deadline, observed):
    key = config["compliance"]["tag_key"]
    kinds = selected_types(config)
    load_resources([f"aws.{kind}" for kind in kinds if kind in TYPES])
    sources, rows, pending = {}, [], []
    for kind in kinds:
        if kind in UNSUPPORTED:
            sources[kind] = {"status": "unsupported", "count": None, "reason": UNSUPPORTED[kind]}
            continue
        if time.monotonic() + 60 >= deadline:
            sources[kind] = {"status": "unscanned", "count": None, "reason": "runtime-budget"}
            continue
        try:
            with custodian_warnings() as warnings:
                manager = manager_for(kind, account)
                query = {"BucketRegion": REGION} if kind == "s3" else None
                resources = manager.resources(query=query)
                count, unknown, seen = 0, 0, set()
                for resource in resources:
                    try:
                        if not in_scope(kind, resource, manager, account):
                            continue
                        row = row_for(kind, resource, manager, key)
                    except Exception as exc:
                        unknown += 1
                        LOG.warning("inventory row type=%s reason=%s", kind, error_code(exc))
                        continue
                    if row["id"] in seen:
                        unknown += 1
                        continue
                    seen.add(row["id"])
                    rows.append(row)
                    count += 1
                    if row["initial"] == "unknown":
                        unknown += 1
                    if row["initial"] == "missing":
                        pending.append((manager, resource, row))
                incomplete = warnings.count or unknown
                sources[kind] = {"status": "partial" if incomplete else "complete", "count": count,
                                 "reason": "inventory warnings or unknown tags" if incomplete else ""}
        except Exception as exc:
            count = sum(row["kind"] == kind for row in rows)
            sources[kind] = {"status": "partial" if count else "failed", "count": count or None, "reason": error_code(exc)}
        LOG.warning("discovery type=%s status=%s count=%s", kind, sources[kind]["status"], sources[kind]["count"])
    trail = session.client("cloudtrail", config=SDK)
    cache, throttle = {}, [0.0]
    for manager, resource, row in pending:
        kind = row["kind"]
        if sources[kind]["status"] != "complete":
            row["reason"] = "incomplete-type-inventory"
            continue
        if time.monotonic() + 45 >= deadline:
            row["reason"] = "owner-resolution-runtime-budget"
            continue
        if kind not in CREATION:
            row["reason"] = "report-only-type"
            continue
        if kind.startswith("ecs-") and not ecs_taggable(manager.get_model(), resource):
            row["reason"] = "unsupported-ecs-arn-format"
            continue
        try:
            email, reason = resolve_creator(kind, resource, account, identity_map, trail, deadline, cache, throttle, observed)
            row["reason"] = reason
            if not email:
                continue
            row["proposed_owner"] = email
            if time.monotonic() + 45 >= deadline:
                row["reason"] = "tagging-runtime-budget"
                continue
            with custodian_warnings() as warnings:
                result, reason = apply_owner(kind, manager, row["id"], resource, key, email,
                                             config["compliance"]["auto_tag"] and writes_enabled, account)
            if result == "auto-tagged" and warnings.count:
                result, reason = "tag-failed", "native-action-warning"
            row.update(result=result, reason=reason)
            if result == "auto-tagged":
                row.update(owner=email, final="compliant")
            elif result == "tag-failed" or reason in ("resource-changed", "resource-scope-unknown", "fresh-tags-unknown"):
                row["final"] = "unknown"
        except Exception as exc:
            row["reason"] = error_code(exc)
            LOG.warning("ownership type=%s status=unresolved reason=%s", kind, row["reason"])
    return sources, rows


def handler(event, context):
    account = os.environ["ACCOUNT_ID"]
    if not re.fullmatch(r"\d{12}", account) or os.environ.get("AWS_REGION", REGION) != REGION:
        raise ValueError("Invalid account or region")
    session = boto3.Session(region_name=REGION)
    if session.client("sts", config=SDK).get_caller_identity()["Account"] != account:
        raise PermissionError("Account boundary mismatch")
    config = load_config()
    mapping = json.loads(os.environ.get("IDENTITY_MAP", "{}"))
    if not isinstance(mapping, dict) or any(not p.startswith(f"arn:aws:iam::{account}:user/") or not EMAIL.fullmatch(e) for p, e in mapping.items()):
        raise ValueError("Invalid approved creator mapping")
    sender = os.environ["SENDER"]
    recipients = json.loads(os.environ["RECIPIENTS"])
    if not EMAIL.fullmatch(sender) or not isinstance(recipients, list) or not 1 <= len(recipients) <= 50 or any(not EMAIL.fullmatch(r) for r in recipients) or len(set(recipients)) != len(recipients):
        raise ValueError("Invalid approved email configuration")
    observed = datetime.now(timezone.utc)
    # Preserve headroom for final SES delivery even with slow discovery.
    deadline = time.monotonic() + max(0, context.get_remaining_time_in_millis() / 1000 - 90)
    try:
        sources, rows = scan(config, account, session, os.environ.get("ENABLE_OWNER_TAG_WRITE") == "true", mapping, deadline, observed)
    except Exception as exc:
        sources = {kind: {"status": "failed", "count": None, "reason": error_code(exc)} for kind in selected_types(config)}
        rows = []
        LOG.warning("inventory failed reason=%s", error_code(exc))
    subject, message, status = render(account, REGION, observed, config["compliance"]["tag_key"], config["report"], sources, rows)
    # A retry after an uncertain SES response can duplicate delivery. POC accepts
    # this and avoids a persistent application delivery ledger.
    session.client("ses", config=SDKConfig(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=15)).send_email(
        Source=sender, Destination={"ToAddresses": recipients},
        Message={"Subject": {"Data": subject, "Charset": "UTF-8"}, "Body": {"Text": {"Data": message, "Charset": "UTF-8"}}})
    result = {"status": status, "resources": len(rows), "auto_tagged": sum(row["result"] == "auto-tagged" for row in rows)}
    LOG.warning("report sent status=%s resources=%s auto_tagged=%s", status, result["resources"], result["auto_tagged"])
    return result
