"""Consolidated plain-text and HTML ownership report for SES."""
from collections import Counter
from html import escape
from pathlib import Path
from string import Template
from zoneinfo import ZoneInfo

TEMPLATE = Template((Path(__file__).resolve().parent.parent / "email-template.html").read_text(encoding="utf-8"))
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
def render(config, observed, sources, rows):
    aws, report = config["aws"], config["report"]
    key = config["ownership"]["tag_key"]
    stamp = observed.astimezone(ZoneInfo(config["schedule"]["timezone"]))
    regions = ", ".join(aws["regions"] + (["global"] if aws["include_global"] else []))
    counts = Counter(r["initial"] for r in rows)
    coverage = Counter(s["status"] for s in sources.values())
    issues = [r for r in rows if r["initial"] != "compliant"]
    errors = [f"{name} · {s['status']} · {s['reason']}" for name, s in sources.items() if s["status"] != "complete"]
    partial = not sources or errors or counts["unknown"] or any(r["reason"].startswith("lookup-") for r in issues)
    status = "Partial" if partial else "Complete"
    subject = f"[AWS ownership] {status} | Review {len(issues)} | {aws['account_id']} | {stamp.date()}"
    note = ("Some checks could not finish. Counts include only observed resources." if partial
            else "Inventory completed. Review missing ownership separately.")
    coverage_counts = f"{len(config['services'])} service groups selected. {coverage['complete']} of {len(sources)} resource and region checks complete."
    lines = [subject, f"{stamp.isoformat()} | {regions} | {key} | Report only", note,
             f"{len(rows)} resources seen, {counts['compliant']} with owner, {counts['missing']} missing, {counts['unknown']} unverified.",
             coverage_counts, "No tags changed.", "Ownership findings"]
    chunks = {"ownership_rows": [], "coverage_rows": [], "operational_rows": []}
    size, omitted = 0, 0

    def add(section, cells):
        nonlocal size, omitted
        cells = [" ".join(str(value).split())[:512] for value in cells]
        plain = " | ".join(cells)
        if section == "ownership_rows":
            html = '<tr style="vertical-align:top;background:#f4f8fb">' + "".join(
                '<td style="border-bottom:2px solid white">' + escape(cell) + "</td>" for cell in cells) + "</tr>"
        else:
            html = "<div>" + escape(plain) + "</div>"
        size += len(html.encode()) + len(plain.encode()) + 2
        if size > MAX_REPORT_BYTES:
            omitted += 1
            return
        chunks[section].append(html)
        lines.append(plain)

    for row in sorted(issues, key=lambda r: r["initial"] != "unknown"):
        owner = "Unverified" if row["initial"] == "unknown" else "Missing"
        reason = row["reason"]
        if reason.startswith("lookup-"):
            reason = f"Creation check incomplete ({reason}). Review CloudTrail."
        add("ownership_rows", [f"{row['kind']} / {row['id']} / {row['region']}", row["method"], owner,
                               f"Unresolved. {reason}"])
    if not issues:
        add("ownership_rows", ["No findings in observed resources.", "", "", ""])
    lines.append("Coverage and errors")
    for error in errors or ["No inventory errors reported."]:
        add("coverage_rows", [error])
    lines.append("Operational status")
    states = Counter((r["kind"], r["region"], r["state"]) for r in rows
                     if r["state"] not in ("unknown", "not-applicable"))
    if report["include_running_resources"] and states:
        for (kind, region, state_name), count in sorted(states.items()):
            add("operational_rows", [kind, region, state_name, count])
    else:
        add("operational_rows", ["No operational details included."])
    truncation = f"{omitted} lines omitted for size. Totals include all observed resources." if omitted else ""
    lines.extend([truncation, "Created through is an estimate. Unknown means missing or conflicting evidence.",
                  "Confirm who manages unresolved resources. Update IaC owners in deployment code."])
    values = dict(account=aws["account_id"], observed=stamp.strftime("%d %b %Y %H:%M %Z"), regions=regions,
                  key=key, mode="Report only", status=status, coverage_note=note, total=len(rows),
                  compliant=counts["compliant"], review=len(issues), existing=counts["compliant"],
                  missing=counts["missing"], unknown=counts["unknown"], unresolved=len(issues),
                  remaining=counts["missing"], final_unknown=counts["unknown"], coverage_counts=coverage_counts,
                  truncation_note=truncation)
    html = TEMPLATE.substitute({k: escape(str(v)) for k, v in values.items()},
                               **{k: "".join(v) for k, v in chunks.items()})
    return subject, "\n".join(lines), html, status
