"""Custodian policy execution against a consistent per-type inventory."""
from copy import deepcopy
from pathlib import Path

from c7n.config import Config
from c7n.policy import PolicyCollection
from c7n.credentials import SessionFactory

from src.shared.policies import validate_files, REQUIRED
from src.shared.runtime import error_code

TYPES = {"aws.ec2": ("EC2", "InstanceId"), "aws.ebs": ("EBS", "VolumeId"),
         "aws.elastic-ip": ("EIP", "AllocationId")}


def collection(policies, settings, directory):
    # Custodian supports formatting placeholders in output paths. Escape
    # literal braces (Windows temporary directories can contain them).
    output = str(directory).replace("{", "{{").replace("}", "}}") + "/{policy_name}"
    options = Config.empty(region=settings.region, account_id=settings.account,
                           output_dir=output, cache="memory", cache_period=0,
                           metrics_enabled=False, log_group=None)
    factory = SessionFactory(settings.region)
    return PolicyCollection.from_data({"policies": policies}, options, session_factory=factory)


def scan(files, settings, directory, store, run):
    definitions = validate_files(files)
    policies = list(collection(definitions, settings, directory))
    raw, matches, sources, errors = {}, {}, {}, []
    for policy in policies:
        if policy.name not in REQUIRED:
            continue
        resource_type, id_key = TYPES[policy.data["resource"]]
        try:
            rows = policy()
            if not isinstance(rows, list) or any(not row.get(id_key) for row in rows):
                raise ValueError("Missing resource inventory output")
            raw[resource_type] = {row[id_key]: row for row in rows}
            sources[resource_type] = {"status": "COMPLETE", "count": len(raw[resource_type])}
            store.put_json(run.prefix + f"{resource_type.lower()}.json", list(raw[resource_type].values()))
            store.put_json(run.prefix + f"policies/{policy.name}/resources.json", rows)
        except Exception as exc:
            raw.pop(resource_type, None)
            sources[resource_type] = {"status": "FAILED", "count": None}
            errors.append({"source": resource_type, "code": error_code(exc)})
    for policy in policies:
        if policy.name in REQUIRED:
            continue
        resource_type, id_key = TYPES[policy.data["resource"]]
        if resource_type not in raw:
            continue
        try:
            # Candidate filters run against the same snapshot as inventory.
            # Deep copy because Custodian annotates matched resources.
            rows = policy.resource_manager.filter_resources(deepcopy(list(raw[resource_type].values())))
            store.put_json(run.prefix + f"policies/{policy.name}/resources.json", rows)
            for row in rows:
                matches.setdefault((resource_type, row[id_key]), []).append(policy.name)
        except Exception as exc:
            sources[resource_type]["status"] = "PARTIAL"
            errors.append({"source": policy.name, "code": error_code(exc)})
    return raw, matches, sources, errors
