"""AWS Lambda scan entry point. No cloud work occurs on import."""
import json
import logging
import os
import tempfile
import time
from pathlib import Path

from src.shared.runtime import Settings, Run, Store, SDK_CONFIG, now, error_code
from src.shared.policies import select_release
from src.scanner.inventory import scan
from src.scanner.history import collect
from src.scanner.records import normalize
from src.scanner.tagging import apply_owner
from src.scanner.lock import acquire, release

log = logging.getLogger(__name__)


def handler(event, context):
    settings = Settings.environment()
    run = Run.parse(event, settings)
    session = settings.session()
    store = Store(session.client("s3", config=SDK_CONFIG), settings)
    ddb = session.client("dynamodb", config=SDK_CONFIG)
    table = os.environ["SCAN_LOCK_TABLE"]
    token = acquire(ddb, table, run.run_id)
    if token is None:
        # Avoid a second scanner or premature reporter for the running scan.
        log.warning("scan run=%s status=LOCK_BUSY", run.run_id)
        return {**run.event(), "scan_lock_status": "BUSY"}
    try:
        return run_locked(settings, run, session, store, context)
    finally:
        release(ddb, table, token)


def run_locked(settings, run, session, store, context):
    prior, _ = store.get_json(run.prefix + "manifest.json", optional=True)
    if prior is not None:
        if (prior.get("account_id") != settings.account or prior.get("region") != settings.region
                or prior.get("as_of_utc") != run.as_of.isoformat()):
            raise ValueError("Existing run ID has different scan inputs")
        return {**run.event(), "scan_lock_status": "COMPLETE"}
    observed = now()
    records, errors, sources, selected = [], [], {}, None
    try:
        if run.mode == "scheduled" and abs((observed - run.as_of).total_seconds()) > 3600:
            raise ValueError("Stale scheduled scan")
        selected, files = select_release(store, run)
        allowlist = {email.strip().lower() for email in json.loads(os.environ.get("OWNER_ALLOWLIST", "[]"))}
        identity_map = json.loads(os.environ.get("IDENTITY_MAP", "{}"))
        exceptions = json.loads(os.environ.get("AFTER_HOURS_EXCEPTIONS", "{}"))
        ec2 = session.client("ec2", config=SDK_CONFIG)
        with tempfile.TemporaryDirectory(prefix="custodian-") as temp:
            directory = Path(temp)
            for name, content in files.items():
                (directory / name).write_bytes(content)
            raw, matches, sources, failures = scan(files, settings, directory, store, run)
            errors.extend(failures)
            remaining = context.get_remaining_time_in_millis() / 1000 if context else 180
            deadline = time.monotonic() + max(0, min(90, remaining - 45))
            history, failures = collect(session.client("cloudtrail", config=SDK_CONFIG),
                                        store, run, raw, deadline)
            errors.extend(failures)
            records, failures = normalize(
                raw, matches, history, settings, run, observed, allowlist, identity_map, exceptions,
                lambda eni: ec2.describe_network_interfaces(NetworkInterfaceIds=[eni])["NetworkInterfaces"][0])
            errors.extend(failures)
            enabled = (os.environ.get("ENABLE_OWNER_TAG_WRITE") == "true" and not errors
                       and abs((observed - run.as_of).total_seconds()) <= 900)
            for row in records:
                apply_owner(row, ec2, settings, directory, enabled, allowlist,
                            scope=os.environ.get("OWNER_WRITE_SCOPE", "explicit"))
                if row["tag_action"] == "error":
                    errors.append({"source": "owner-tag", "code": row["tag_reason"]})
                    enabled = False
    except Exception as exc:
        errors.append({"source": "scan", "code": error_code(exc)})
    for kind in ("EC2", "EBS", "EIP"):
        sources.setdefault(kind, {"status": "FAILED", "count": None})
    status = "COMPLETE" if not errors and all(s["status"] == "COMPLETE" for s in sources.values()) else (
        "PARTIAL" if any(s["count"] is not None for s in sources.values()) else "FAILED")
    for row in records:
        row["scan_status"] = status
    selection = selected or {}
    manifest = {
        "run_id": run.run_id, "account_id": settings.account, "region": settings.region,
        "as_of_utc": run.as_of.isoformat(), "observed_at_utc": observed.isoformat(),
        "completed_at_utc": now().isoformat(), "report_date": run.date,
        "mode": run.mode, "status": status, "sources": sources, "errors": errors,
        "record_count": len(records), "policy_release": selection.get("manifest", {}).get("release_id"),
        "policy_manifest_version": selection.get("manifest_version"),
        "policy_versions": selection.get("manifest", {}).get("files", {})
    }
    store.put_json(run.prefix + "records.json", records)
    store.put_json(run.prefix + "manifest.json", manifest, immutable=True)
    log.warning("scan run=%s status=%s count=%d", run.run_id, status, len(records))
    return {**run.event(), "scan_lock_status": "COMPLETE"}
