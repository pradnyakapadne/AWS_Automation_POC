"""Generate a synthetic four-resource report without AWS clients."""
from pathlib import Path
from tests.unit.test_core import SETTINGS, RUN, TIMESTAMP, EMAIL, PRINCIPAL, RATES, synthetic_inventory
from src.scanner.records import normalize
from src.reporter.handler import failure_manifest
from src.reporter.render import render
from src.shared.runtime import json_bytes


def main():
    raw = synthetic_inventory()
    records, _ = normalize(raw, {},
                           {"EC2/i-001": {"created_at_utc": TIMESTAMP.isoformat(), "principals": [PRINCIPAL]}},
                           SETTINGS, RUN, TIMESTAMP, {EMAIL}, {PRINCIPAL: EMAIL}, {}, lambda _: {})
    manifest = failure_manifest(SETTINGS, RUN, "Synthetic")
    manifest.update(status="COMPLETE", errors=[], record_count=len(records), policy_release="synthetic-release",
                    observed_at_utc=TIMESTAMP.isoformat(), completed_at_utc=TIMESTAMP.isoformat(),
                    sources={key: {"status": "COMPLETE", "count": len(value)} for key, value in raw.items()})
    report, _, html, text = render(manifest, records, RATES, "SYNTHETIC OFFLINE DEMO")
    destination = Path("build/preview")
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "report.html").write_text(html, encoding="utf-8")
    (destination / "report.json").write_bytes(json_bytes(report))
    (destination / "report.txt").write_text(text, encoding="utf-8")
    print(f"Synthetic HTML report: {destination / 'report.html'}")


if __name__ == "__main__":
    main()
