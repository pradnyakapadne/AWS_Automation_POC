"""Create the consolidated HTML and text email from normalized evidence."""
from collections import Counter
from decimal import Decimal
from html import escape

from src.reporter.costs import estimate, validate_catalog
from src.shared.runtime import IST, utc

DISCLAIMER = ("Estimates assume unchanged state for the next 24 hours. "
              "They exclude discounts, taxes, data transfer, snapshots, CPU credits and "
              "automatically assigned public IPv4. Stopping EC2 removes future running compute "
              "charges only; EBS and allocated EIP charges continue. Running is an attention flag, "
              "not proof of idleness. Known subtotal excludes unknown charges.")


def money(value):
    return "Unknown" if value is None else "$" + f"{Decimal(value):.6f}"


def row_values(row):
    return [row["resource_type"], row["resource_id"], row.get("name") or "",
            row.get("owner") or "Unknown",
            row["owner_status"] + (" (was " + row["owner_status_before"] + ")" if row.get("owner_status_before") else ""),
            row["state"],
            row["created_today"], row.get("created_at_utc") or "Unknown",
            ", ".join(row.get("related_resource_ids", [])),
            ", ".join(row.get("findings", [])),
            ", ".join(row.get("matched_policies", [])),
            row.get("exception_expiry") or "", row.get("tag_action", "") + " / " + row.get("tag_reason", ""),
            money(row["hourly_cost_usd"]), money(row["projected_24h_usd"]), row["cost_basis"]]


def table(rows):
    headers = ["Type", "ID", "Name", "Owner", "Owner status", "State", "Created today", "Creation UTC",
               "Related resources", "Findings", "Matched policies", "Exception expiry",
               "Owner tagging", "USD/h", "USD/24h", "Cost basis"]
    html = "<table border='1' cellpadding='5' cellspacing='0'><thead><tr>" + "".join(
        f"<th>{escape(header)}</th>" for header in headers) + "</tr></thead><tbody>"
    return html + "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>"
                                           for value in row_values(row)) + "</tr>" for row in rows) + "</tbody></table>"


def render(manifest, records, rates, alias):
    validate_catalog(rates, manifest["region"])
    unique = {}
    for item in records:
        key = (item["account_id"], item["region"], item["resource_type"], item["resource_id"])
        if key[0:2] != (manifest["account_id"], manifest["region"]) or key in unique:
            raise ValueError("Unexpected or duplicate inventory record")
        unique[key] = estimate(dict(item), rates)
    rows = [unique[key] for key in sorted(unique)]
    known = sum((Decimal(row["projected_24h_usd"]) for row in rows
                 if row["projected_24h_usd"] is not None), Decimal(0))
    opportunity = sum((Decimal(row["projected_24h_usd"]) for row in rows
                       if row["resource_type"] == "EC2" and row["state"] == "running"
                       and not row["exception_expiry"] and row["projected_24h_usd"] is not None), Decimal(0))
    unknown = sum(row["cost_incomplete"] for row in rows)
    findings = Counter(flag for row in rows for flag in row["findings"])
    statuses = Counter(f"{row['resource_type']} {row['state']}" for row in rows)
    created = [row for row in rows if row["created_today"] == "yes"]
    attention = [row for row in rows if row["findings"] or row.get("matched_policies") or row["tag_action"] == "error"]
    # An empty successful inventory and a failed inventory are distinct.
    summary = [f"{alias} | {manifest['region']} | {manifest['report_date']} IST",
               f"Status {manifest['status']} | policy release {manifest.get('policy_release') or 'unknown'}",
               f"Observation {utc(manifest['observed_at_utc']).astimezone(IST).isoformat()}",
               f"Scan completed {utc(manifest['completed_at_utc']).astimezone(IST).isoformat()}",
               f"Report mode {manifest['mode']} | rates as of {rates['as_of']}",
               "Sources " + ", ".join(f"{k}: {v['status']} ({v['count'] if v['count'] is not None else 'unknown'})"
                                     for k, v in manifest["sources"].items()),
               f"Known resources {len(rows)} | created today {len(created)} | age unknown "
               f"{sum(row['created_today']=='unknown' for row in rows)}",
               "States " + ", ".join(f"{name} {count}" for name, count in sorted(statuses.items())),
               "Findings " + ", ".join(f"{name} {count}" for name, count in sorted(findings.items())),
               f"Known 24h subtotal {money(known)} | rows with unknown costs {unknown}",
               f"Known potential 24h compute reduction for running EC2 without exceptions {money(opportunity)}"]
    if utc(manifest["as_of_utc"]).astimezone(IST).weekday() >= 5:
        summary.append("Weekend report")
    if manifest["status"] != "COMPLETE":
        summary.append("WARNING: scan incomplete; missing sources are unknown.")
    if manifest["errors"]:
        summary.append("Errors " + ", ".join(f"{e['source']} / {e['code']}" for e in manifest["errors"]))
    report = {"manifest": manifest, "summary": summary, "known_24h_usd": str(known),
              "known_potential_compute_reduction_24h_usd": str(opportunity),
              "unknown_cost_rows": unknown, "records": rows, "disclaimer": DISCLAIMER}
    subject = f"[POC][Custodian] AWS EOD cost review {manifest['report_date']} IST"
    if manifest["status"] != "COMPLETE":
        subject += " - " + manifest["status"]
    html = ("<!doctype html><html><body style='font-family:Arial,sans-serif;color:#223344'>"
            f"<h1>{escape(subject)}</h1><ul>" + "".join(f"<li>{escape(item)}</li>" for item in summary)
            + "</ul><h2>Created today</h2>" + table(created)
            + "<h2>Attention</h2>" + table(attention)
            + "<h2>All resources</h2>" + table(rows) + f"<p>{escape(DISCLAIMER)}</p></body></html>")
    plain = "\n".join([subject, *summary, "", DISCLAIMER, "", "ALL RESOURCES",
                       *[" | ".join(str(value) for value in row_values(row)) for row in rows]])
    return report, subject, html, plain
