"""Correlate successful CloudTrail creation events without guessing provenance."""
import json
import time
from datetime import timedelta

from src.shared.runtime import IST, utc, now, error_code

EVENTS = {"RunInstances": "EC2", "CreateVolume": "EBS", "AllocateAddress": "EIP"}


def event_records(envelope, account, region):
    event = json.loads(envelope["CloudTrailEvent"])
    if (event.get("errorCode") or event.get("errorMessage")
            or event.get("awsRegion") != region
            or event.get("recipientAccountId") != account
            or event.get("eventSource") != "ec2.amazonaws.com"):
        return []
    name = event.get("eventName")
    response = event.get("responseElements") or {}
    if name == "RunInstances":
        ids = [item.get("instanceId") for item in response.get("instancesSet", {}).get("items", [])]
    elif name == "CreateVolume":
        ids = [response.get("volumeId")]
    elif name == "AllocateAddress":
        ids = [response.get("allocationId")]
    else:
        return []
    identity = event.get("userIdentity") or {}
    issuer = identity.get("sessionContext", {}).get("sessionIssuer", {})
    principals = sorted(set(filter(None, [identity.get("arn"), issuer.get("arn")])))
    return [(EVENTS[name], resource_id, {
        "created_at_utc": utc(event["eventTime"]).isoformat(),
        "principals": principals, "event_id": event.get("eventID")
    }) for resource_id in ids if resource_id]


def collect(client, store, run, raw, deadline):
    errors, found = [], {}
    cache_read = True
    try:
        found, _ = store.get_json(store.settings.history_key, optional=True)
        found = found or {}
    except Exception as exc:
        cache_read = False
        errors.append({"source": "creation-cache", "code": error_code(exc)})
    previous_cache = dict(found)
    needed = {f"{kind}/{resource_id}" for kind, rows in raw.items() for resource_id in rows}
    observation = now()
    day = run.as_of.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    start_today = day.astimezone(observation.tzinfo)
    end_today = min(start_today + timedelta(days=1), observation)
    oldest = observation - timedelta(days=89, hours=23)
    windows = []
    if max(start_today, oldest) < end_today:
        windows.append((max(start_today, oldest), end_today))
    if oldest < observation:
        # Start with the report-day window, then bounded backfill. Current
        # inventory may include resources created after a synthetic test date.
        windows.append((oldest, observation))
    last_call = 0.0
    for index, (start, end) in enumerate(windows):
        for name, kind in EVENTS.items():
            target = {key for key in needed if key.startswith(kind + "/")}
            if not target or (index and target <= found.keys()):
                continue
            token = None
            try:
                for _ in range(20):
                    if time.monotonic() > deadline:
                        raise TimeoutError("History lookup budget exhausted")
                    time.sleep(max(0, 0.55 - (time.monotonic() - last_call)))
                    params = dict(LookupAttributes=[{"AttributeKey": "EventName", "AttributeValue": name}],
                                  StartTime=start, EndTime=end, MaxResults=50)
                    if token:
                        params["NextToken"] = token
                    last_call = time.monotonic()
                    page = client.lookup_events(**params)
                    for item in page.get("Events", []):
                        for event_type, resource_id, evidence in event_records(
                                item, store.settings.account, store.settings.region):
                            key = f"{event_type}/{resource_id}"
                            if key in target:
                                previous = found.get(key)
                                if previous and previous["created_at_utc"] != evidence["created_at_utc"]:
                                    found[key] = {"created_at_utc": None, "principals": [], "conflict": True}
                                elif not previous or not previous.get("conflict"):
                                    found[key] = evidence
                    token = page.get("NextToken")
                    if not token or (index and target <= found.keys()):
                        break
                else:
                    errors.append({"source": f"history-{name}", "code": "PageLimit"})
            except Exception as exc:
                errors.append({"source": f"history-{name}", "code": error_code(exc)})
    if cache_read and found != previous_cache:
        try:
            # The scanner holds the DynamoDB lease. This cache contains
            # only confirmed creation facts, not raw CloudTrail payloads.
            store.put_json(store.settings.history_key, found)
        except Exception as exc:
            errors.append({"source": "creation-cache", "code": error_code(exc)})
    return found, errors
