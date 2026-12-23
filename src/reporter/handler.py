"""Report only from the current run's private evidence."""
import json
import logging
import os
from pathlib import Path

from botocore.config import Config
from botocore.exceptions import ClientError
from src.shared.runtime import Settings, Run, Store, SDK_CONFIG, now, error_code
from src.reporter.render import render
from src.reporter.delivery import send_once

log = logging.getLogger(__name__)


def failure_manifest(settings, run, code):
    return {"account_id": settings.account, "region": settings.region, "run_id": run.run_id,
            "report_date": run.date, "as_of_utc": run.as_of.isoformat(), "observed_at_utc": now().isoformat(),
            "completed_at_utc": now().isoformat(), "mode": run.mode, "status": "FAILED",
            "record_count": 0, "policy_release": None,
            "sources": {kind: {"status": "FAILED", "count": None} for kind in ("EC2", "EBS", "EIP")},
            "errors": [{"source": "scan-evidence", "code": code}]}


def handler(event, context):
    settings = Settings.environment()
    run = Run.parse(event, settings)
    session = settings.session()
    store = Store(session.client("s3", config=SDK_CONFIG), settings)
    try:
        manifest, _ = store.get_json(run.prefix + "manifest.json")
        records, _ = store.get_json(run.prefix + "records.json")
        if (manifest["account_id"] != settings.account or manifest["region"] != settings.region
                or manifest["run_id"] != run.run_id or manifest["as_of_utc"] != run.as_of.isoformat()
                or manifest["record_count"] != len(records)
                or manifest["status"] not in {"COMPLETE", "PARTIAL", "FAILED"}):
            raise ValueError("Mismatched scan evidence")
    except Exception as exc:
        manifest, records = failure_manifest(settings, run, error_code(exc)), []
    rates = json.loads(Path(os.environ.get("RATES_FILE", "rates/mumbai.json")).read_text(encoding="utf-8"))
    try:
        report, subject, html, text = render(manifest, records, rates, settings.alias)
    except (ValueError, KeyError, TypeError) as exc:
        manifest = failure_manifest(settings, run, error_code(exc))
        report, subject, html, text = render(manifest, [], rates, settings.alias)
    # Freeze the message and evidence before the initial SES attempt. A retry
    # cannot overwrite the previously selected report with changed inputs.
    payload_key = run.prefix + "delivery-payload.json"
    payload = {"report": report, "subject": subject, "html": html, "text": text}
    try:
        store.put_json(payload_key, payload, immutable=True)
    except ClientError as exc:
        if error_code(exc) not in {"PreconditionFailed", "ConditionalRequestConflict", "412", "409"}:
            raise
        payload, _ = store.get_json(payload_key)
    report, subject, html, text = (payload[k] for k in ("report", "subject", "html", "text"))
    manifest = report["manifest"]
    store.put_json(run.prefix + "report.json", report)
    store.put(run.prefix + "report.html", html.encode(), "text/html; charset=utf-8")
    if os.environ.get("EMAIL_DELIVERY_ENABLED", "false") != "true":
        log.warning("report run=%s status=DELIVERY_DISABLED", run.run_id)
        return {"run_id": run.run_id, "delivery": "DISABLED", "scan_status": manifest["status"]}
    status = send_once(session.client("dynamodb", config=SDK_CONFIG),
                       session.client("ses", config=Config(retries={"total_max_attempts": 1},
                                                          connect_timeout=5, read_timeout=20)),
                       os.environ["SEND_TABLE"], run.run_id, os.environ["SENDER"],
                       json.loads(os.environ["RECIPIENTS"]), subject, html, text)
    log.warning("report run=%s status=%s", run.run_id, status)
    if status == "AMBIGUOUS":
        raise RuntimeError("Email attempt uncertain; operator review required")
    return {"run_id": run.run_id, "delivery": status, "scan_status": manifest["status"]}
