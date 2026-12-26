"""One scheduled Cloud Custodian scan, read-only creator review and SES report."""
import hashlib
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import boto3
import yaml
from botocore.config import Config as SDKConfig
from c7n import schema
from c7n.config import Config
from c7n.credentials import SessionFactory
from c7n.policy import PolicyCollection
from c7n.resources import load_resources
from c7n.utils import jmespath_search, reset_session_cache

from src.ownership import CREATION, error_code, missing, resolve_creator, tag_readable, tag_value
from src.report import render, state

LOG = logging.getLogger(__name__)
CONFIG = Path(__file__).resolve().parent.parent / "config.yaml"
POLICIES = Path(__file__).resolve().parent.parent / "policies.yml"
SDK = SDKConfig(retries={"mode": "standard", "total_max_attempts": 2}, connect_timeout=5, read_timeout=15)


class ConfigLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate configuration key")
        return super().construct_mapping(node, deep=deep)


def manager_for(kind, account, region, global_scope=False, deadline=None):
    definition = {"name": f"inventory-{kind}", "resource": f"aws.{kind}"}
    if kind == "wafv2" and global_scope:
        definition["query"] = [{"Scope": "CLOUDFRONT"}]
    options = Config.empty(region=region, account_id=account, cache="memory", cache_period=0, metrics_enabled=False)
    factory = SessionFactory(region)
    # Set standard SDK retries and bounded connection/read timeouts for native
    # Custodian clients. Its own underlying pagination may still consume time.
    def configure(session):
        session._session.set_default_client_config(SDK)
        if deadline is not None:
            def check_budget(**kwargs):
                if time.monotonic() + 25 >= deadline:
                    raise TimeoutError("Inventory budget exhausted")
            session.events.register("before-call.*.*", check_budget)

        # ECS describes and universal tagging may return per-item failures
        # in a successful HTTP response. Capture only the fact, never payloads.
        def check_response(parsed, **kwargs):
            if isinstance(parsed, dict) and (parsed.get("failures") or parsed.get("FailedResourcesMap")):
                logging.getLogger("custodian").warning("API returned partial failures")
        session.events.register("after-call.*.*", check_response)
    factory.set_subscribers([configure])
    payload = {"policies": [definition]}
    policy = next(iter(PolicyCollection.from_data(payload, options, session_factory=factory)))
    policy.validate()
    return policy.resource_manager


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


EMAIL = re.compile(r"[^@\s<>{},]+@[^@\s<>{},]+\.[^@\s<>{},]+")
FIELDS = {
    "aws": {"account_id", "home_region", "regions", "include_global"},
    "ownership": {"tag_key", "auto_tag", "allowed_email_domains"},
    "schedule": {"enabled", "expression", "timezone"},
    "report": {"sender", "recipients", "include_running_resources"},
}


def load_config(path=CONFIG):
    cfg = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=ConfigLoader)
    if set(cfg) != set(FIELDS) | {"services"} or any(set(cfg[k]) != fields for k, fields in FIELDS.items()):
        raise ValueError("Unknown or missing configuration fields")
    aws, owner, schedule, report = (cfg[k] for k in FIELDS)
    for values in (cfg["services"], aws["regions"], owner["allowed_email_domains"], report["recipients"]):
        if (not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values)
                or len(values) != len(set(values))):
            raise ValueError("Expected nonempty distinct strings")
    if any(type(x) is not bool for x in (aws["include_global"], owner["auto_tag"], schedule["enabled"],
                                         report["include_running_resources"])):
        raise ValueError("Expected boolean switches")
    if owner["auto_tag"]:
        raise ValueError("Tagging requires a reliable management inventory and separate write approval")
    if not isinstance(aws["account_id"], str) or not re.fullmatch(r"(?!000000000000)[0-9]{12}", aws["account_id"]):
        raise ValueError("Invalid standalone account")
    regions = set(boto3.Session().get_available_regions("ec2", partition_name="aws"))
    if not regions.issuperset([aws["home_region"], *aws["regions"]]):
        raise ValueError("Unknown AWS region")
    if not re.fullmatch(r"(?!aws:)[\w .:/=+@-]{1,128}", owner["tag_key"], re.I) or not owner["tag_key"].strip():
        raise ValueError("Invalid owner tag key")
    for domain in owner["allowed_email_domains"]:
        if not re.fullmatch(r"@(?:[a-z0-9]+(?:-[a-z0-9]+)*\.)+[a-z]{2,63}", domain):
            raise ValueError("Use exact lowercase @domains")
    if len(report["recipients"]) > 50 or not all(EMAIL.fullmatch(a) for a in [report["sender"], *report["recipients"]]):
        raise ValueError("Invalid SES destination")
    ZoneInfo(schedule["timezone"])
    if not re.fullmatch(r"cron\(([0-5]?\d) ([01]?\d|2[0-3]) \* \* \? \*\)", schedule["expression"]):
        raise ValueError("Use a daily Scheduler cron expression")
    return cfg


def selected_types(config):
    groups = yaml.load(POLICIES.read_text(encoding="utf-8"), Loader=ConfigLoader)
    selected = {}
    for name in config["services"]:
        if name not in groups:
            raise ValueError(f"Unsupported service {name}")
        group = groups[name]
        if not set(group).issubset({"resources", "read", "global_read", "global", "both"}):
            raise ValueError(f"Unexpected catalog fields in {name}")
        variants = {item.removeprefix("aws.") for item in group["resources"]}
        global_only, both = set(group.get("global", [])), set(group.get("both", []))
        if (global_only & both) or not (global_only | both) <= variants:
            raise ValueError(f"Invalid scope for {name}")
        for action in group.get("read", []) + group.get("global_read", []):
            if not re.fullmatch(r"[a-z0-9-]+:(?:List|Get|Describe|GET)[A-Za-z0-9]*", action):
                raise ValueError(f"Unexpected discovery permission in {name}")
        for resource in group["resources"]:
            kind = resource.removeprefix("aws.")
            if not resource.startswith("aws.") or kind in selected:
                raise ValueError(f"Invalid or duplicate resource {resource}")
            scopes = [] if kind in group.get("global", []) else list(config["aws"]["regions"])
            if config["aws"]["include_global"] and (not scopes or kind in group.get("both", [])):
                scopes.append("global")
            selected[kind] = scopes
    if not any(selected.values()):
        raise ValueError("No targets in the selected scope")
    load_resources([f"aws.{kind}" for kind in selected])
    return selected


def validate(path=CONFIG):
    """Validate the packaged inventory offline, including the native schema."""
    config = load_config(path)
    kinds = selected_types(config)
    definitions = [{"name": f"inventory-{k}", "resource": f"aws.{k}"} for k in kinds]
    errors = schema.validate({"policies": definitions})
    if errors:
        raise ValueError(str(errors[0])[:300])
    for kind, scopes in kinds.items():
        for scope in dict.fromkeys(r == "global" for r in scopes):
            manager_for(kind, config["aws"]["account_id"], "us-east-1" if scope else config["aws"]["regions"][0], scope)
    return list(kinds)


def inventory(manager, kind, session, region, deadline=None):
    if kind != "s3":
        return manager.resources()
    # Restrict ListBuckets before making any bucket-specific call.
    s3 = session.client("s3", config=SDK)
    buckets = manager.resources(query={"BucketRegion": region}, augment=False)
    for bucket in buckets:
        if deadline is not None and time.monotonic() + 25 >= deadline:
            raise TimeoutError("Bucket discovery budget exhausted")
        if bucket.get("BucketRegion") != region:
            raise ValueError("Unverified bucket location")
        try:
            bucket["Tags"] = s3.get_bucket_tagging(
                Bucket=bucket["Name"], ExpectedBucketOwner=manager.config.account_id)["TagSet"]
        except s3.exceptions.ClientError as exc:
            if error_code(exc) == "NoSuchTagSet":
                bucket["Tags"] = []
            else:
                bucket["c7n:DeniedMethods"] = ["GetBucketTagging"]
    return buckets


def row_for(kind, resource, manager, key, scope):
    model = manager.get_model()
    identifier = jmespath_search(model.id, resource)
    if kind == "rest-stage":
        identifier = f"{resource['restApiId']}/{resource['stageName']}"
    elif kind == "launch-template-version":
        identifier = f"{resource['LaunchTemplateId']}:{resource['VersionNumber']}"
    elif kind == "rrset":
        identifier = f"{resource['c7n:parent-id']}:{resource['Name']}:{resource['Type']}:{resource.get('SetIdentifier', '')}"
    elif kind in ("rest-resource", "apigwv2-stage", "apigwv2-route", "event-rule-target",
                  "ecr-image", "log-metric", "event-rule"):
        parent = (resource.get("c7n:parent-id") or resource.get("restApiId") or resource.get("repositoryName")
                  or resource.get("logGroupName") or resource.get("EventBusName") or resource.get("Arn"))
        if identifier and parent:
            identifier = f"{parent}/{identifier}"
    if not identifier:
        raise ValueError("Missing identifier")
    owner = tag_value(resource, key)
    if not tag_readable(kind, resource) or (owner is not None and not isinstance(owner, str)):
        status = "unknown"
    else:
        status = "missing" if missing(owner) else "compliant"
    return {"kind": kind, "id": str(identifier), "region": scope, "owner": owner, "initial": status,
            "method": "Unknown", "reason": "Verify tag access or tag support." if status == "unknown" else "",
            "state": state(kind, resource)}


def scan(config, deadline, observed):
    aws, settings = config["aws"], config["ownership"]
    account = aws["account_id"]
    sources, rows, pending, seen = {}, [], [], set()
    sessions, trails, cache, throttle = {}, {}, {}, [0.0]
    reset_session_cache()
    for kind, scopes in selected_types(config).items():
        for scope in scopes:
            region = "us-east-1" if scope == "global" else scope
            name = f"{kind} / {scope}"
            source = sources[name] = {"status": "unscanned", "count": None, "reason": "runtime budget"}
            if time.monotonic() + 60 >= deadline:
                continue
            try:
                if region not in sessions:
                    sessions[region] = boto3.Session(region_name=region)
                with custodian_warnings() as warnings:
                    manager = manager_for(kind, account, region, scope == "global", deadline)
                    resources = inventory(manager, kind, sessions[region], region, deadline)
                    source.update(status="complete", count=0, reason="")
                    for resource in resources:
                        if kind == "ec2" and resource.get("State", {}).get("Name") == "terminated":
                            continue
                        if kind == "ebs-snapshot" and resource.get("OwnerId") != account:
                            continue
                        try:
                            row = row_for(kind, resource, manager, settings["tag_key"], scope)
                        except Exception as exc:
                            source.update(status="partial", reason=error_code(exc))
                            continue
                        identity = (kind, scope, row["id"])
                        if identity in seen:
                            source.update(status="partial", reason="Duplicate identifier")
                            continue
                        seen.add(identity)
                        rows.append(row)
                        source["count"] += 1
                        if row["initial"] == "missing":
                            # Retain only evidence fields. Lambda metadata may contain sensitive settings.
                            spec = CREATION.get(kind)
                            keys = {"Tags", "tags"}
                            if spec:
                                keys.add(spec[3].split(".")[0])
                                if spec[4]:
                                    keys.add(spec[4])
                            pending.append((region, {k: resource[k] for k in keys if k in resource}, row))
                        elif row["initial"] == "unknown":
                            source.update(status="partial", reason="Tag access or tagging support unavailable")
                    if warnings.count:
                        source.update(status="partial", reason="Inventory returned warnings")
            except Exception as exc:
                source.update(status="failed", reason=error_code(exc))
    for region, resource, row in pending:
        if time.monotonic() + 30 >= deadline:
            row["reason"] = "lookup-runtime-budget"
            continue
        try:
            if region not in trails:
                trails[region] = sessions[region].client("cloudtrail", config=SDK)
            row["method"], row["reason"] = resolve_creator(
                row["kind"], resource, account, settings["allowed_email_domains"],
                trails[region], deadline, cache, throttle, observed)
        except Exception as exc:
            row["reason"] = f"lookup-{error_code(exc)}"
    return sources, rows


def handler(event, context):
    config = load_config()
    aws, report = config["aws"], config["report"]
    account, region = aws["account_id"], aws["home_region"]
    revision = hashlib.sha256(CONFIG.read_bytes() + POLICIES.read_bytes()).hexdigest()
    if (os.environ["ACCOUNT_ID"] != account or os.environ["AWS_REGION"] != region
            or os.environ["SCAN_REVISION"] != revision):
        raise PermissionError("Deployment settings differ from the reviewed image")
    session = boto3.Session(region_name=region)
    if session.client("sts", config=SDK).get_caller_identity()["Account"] != account:
        raise PermissionError("Account boundary mismatch")
    observed = datetime.now(timezone.utc)
    deadline = time.monotonic() + context.get_remaining_time_in_millis() / 1000 - 90
    try:
        sources, rows = scan(config, deadline, observed)
    except Exception as exc:
        sources = {"Inventory": {"status": "failed", "count": None, "reason": error_code(exc)}}
        rows = []
    subject, plain, html, status = render(config, observed, sources, rows)
    session.client("ses", config=SDKConfig(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=15)).send_email(
        Source=report["sender"], Destination={"ToAddresses": report["recipients"]},
        Message={"Subject": {"Data": subject, "Charset": "UTF-8"},
                 "Body": {"Text": {"Data": plain, "Charset": "UTF-8"}, "Html": {"Data": html, "Charset": "UTF-8"}}})
    LOG.info("report sent status=%s resources=%d", status, len(rows))
    return {"status": status, "resources": len(rows), "auto_tagged": 0}
