"""One bounded plain-text SES report, with explicit coverage and outcomes."""
from collections import Counter
from datetime import timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
MAX_REPORT_BYTES = 1_000_000


def state(kind, resource):
    if kind == "ec2":
        return resource.get("State", {}).get("Name", "unknown")
    if kind == "elastic-ip":
        return "associated" if resource.get("AssociationId") else "allocated-unassociated"
    if kind == "ecs-task":
        return resource.get("lastStatus", "unknown")
    if kind == "ecs-service":
        if "runningCount" in resource:
            return f"{resource.get('status', 'unknown')} ({resource['runningCount']}/{resource.get('desiredCount', '?')} tasks)"
    if kind == "app-elb":
        return resource.get("State", {}).get("Code", "unknown")
    if kind == "elb":
        return "provisioned"  # Classic ELB inventory does not establish health.
    for key in ("State", "Status", "status", "DBInstanceStatus", "TableStatus"):
        if isinstance(resource.get(key), str):
            return resource[key]
    if kind in ("s3", "rds-param-group", "rds-cluster-param-group", "rds-subnet-group", "app-elb-target-group"):
        return "not-applicable"
    return "unknown"


def render(account, region, observed, key, report, sources, rows):
    initial = Counter(row["initial"] for row in rows)
    outcomes = Counter(row["result"] for row in rows)
    final = Counter(row["final"] for row in rows)
    partial = (not any(s["status"] == "complete" for s in sources.values())
               or any(s["status"] in ("failed", "partial", "unscanned") for s in sources.values())
               or outcomes["tag-failed"] > 0 or final["unknown"] > 0
               or any(row["reason"].startswith("lookup-") or row["reason"].endswith("runtime-budget") for row in rows))
    status = "PARTIAL" if partial else "COMPLETE"
    stamp = observed.astimezone(IST)
    subject = f"[POC][Custodian] AWS ownership review {stamp.date()} IST - {status}"
    lines = [subject, f"Account {account} | Region {region} | {stamp.isoformat()}",
             f"Coverage status: {status} for eligible types. Unsupported types are listed separately. Ownership tag: {key}",
             f"Types attempted: {sum(s['status'] not in ('unsupported', 'unscanned') for s in sources.values())}; "
             f"succeeded: {sum(s['status'] == 'complete' for s in sources.values())}; "
             f"failed/partial: {sum(s['status'] in ('failed', 'partial') for s in sources.values())}; "
             f"skipped: {sum(s['status'] in ('unsupported', 'unscanned') for s in sources.values())}",
             f"Known resources: {len(rows)} | Initially compliant: {initial['compliant']} | Initially missing: {initial['missing']} | Unknown: {initial['unknown']}",
             f"Auto-tagged: {outcomes['auto-tagged']} | Unresolved: {outcomes['unresolved']} | Tag failures: {outcomes['tag-failed']}",
             f"Final compliant: {final['compliant']} | Final missing: {final['missing']} | Final unknown: {final['unknown']}",
             "Unresolved/failed reasons: " + (", ".join(f"{reason}={count}" for reason, count in sorted(Counter(row["reason"] for row in rows if row["result"] in ("unresolved", "tag-failed") or row["final"] == "unknown").items())) or "none"),
             "", "Resource type coverage"]
    for kind, result in sources.items():
        lines.append(f"{kind}: {result['status']} ({result['count'] if result['count'] is not None else 'unknown'}) {result.get('reason', '')}")
    lines.extend(["", "Resource details"])
    details = []
    for row in rows:
        if not report["include_compliance"] and (not report["include_running_resources"] or row["state"] in ("unknown", "not-applicable")):
            continue
        parts = [row["kind"], row["id"], row["region"]]
        if report["include_compliance"]:
            parts += [f"owner={row['owner'] or 'Unknown'}", f"{row['initial']} -> {row['final']}", f"{row['result']} ({row['reason']})"]
            if row.get("proposed_owner") and row["result"] != "auto-tagged":
                parts.append(f"verified creator owner={row['proposed_owner']}")
        if report["include_running_resources"]:
            parts.append(f"state={row['state']}")
        details.append(" | ".join(str(p).replace("\r", " ").replace("\n", " ") for p in parts))
    size = sum(len(line.encode("utf-8")) + 1 for line in lines)
    for index, line in enumerate(details):
        size += len(line.encode("utf-8")) + 1
        if size > MAX_REPORT_BYTES - 200:
            lines.append(f"[Truncated: {len(details) - index} additional resource rows omitted; totals above include them.]")
            break
        lines.append(line)
    return subject, "\n".join(lines), status
