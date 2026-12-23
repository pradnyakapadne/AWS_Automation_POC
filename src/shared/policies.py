"""Validate and retrieve one immutable policy release per scan."""
import hashlib
import json
import re
from importlib.metadata import version
from pathlib import Path

import yaml
from botocore.exceptions import ClientError
from c7n.config import Config
from c7n.policy import PolicyCollection
from c7n.resources import load_resources
from c7n import schema

from src.shared.runtime import SAFE_ID, error_code

FILES = {"ec2.yml": "aws.ec2", "ebs.yml": "aws.ebs", "eip.yml": "aws.elastic-ip"}
REQUIRED = {name.replace(".yml", "-inventory"): resource for name, resource in FILES.items()}
POLICY_FIELDS = {"name", "resource", "description", "filters"}

def check_filters(filters):
    if not isinstance(filters, list):
        raise ValueError("Filters must be a list")
    for item in filters:
        if not isinstance(item, dict):
            raise ValueError("Use value or boolean filters for this POC")
        if len(item) == 1 and next(iter(item)) in {"and", "or", "not"}:
            check_filters(next(iter(item.values())))
        elif "type" in item:
            if item["type"] != "value" or set(item) - {"type", "key", "value", "op", "value_type"}:
                raise ValueError("Unsupported detection filter")
        elif len(item) != 1:
            raise ValueError("Invalid shorthand filter")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_files(files):
    if set(files) != set(FILES):
        raise ValueError("Expected exactly three policy files")
    policies, names = [], set()
    for name, data in files.items():
        if len(data) > 128_000:
            raise ValueError("Policy file too large")
        document = yaml.safe_load(data)
        if not isinstance(document, dict) or set(document) != {"policies"}:
            raise ValueError("Invalid YAML structure")
        for policy in document["policies"]:
            if not isinstance(policy, dict) or set(policy) - POLICY_FIELDS:
                raise ValueError("Only pull-mode detection policies are allowed")
            policy_name = policy.get("name", "")
            if (not SAFE_ID.fullmatch(policy_name) or policy_name in names
                    or policy.get("resource") != FILES[name]):
                raise ValueError("Invalid policy name, resource, or duplicate")
            if policy_name in REQUIRED and (REQUIRED[policy_name] != policy["resource"]
                                             or policy.get("filters")):
                raise ValueError("Mandatory inventory must be unfiltered")
            check_filters(policy.get("filters", []))
            names.add(policy_name)
            policies.append(policy)
            if len(policies) > 100:
                raise ValueError("Too many policies for this POC")
    if not set(REQUIRED) <= names:
        raise ValueError("Missing mandatory inventory")
    load_resources(list(FILES.values()))
    result = schema.validate({"policies": policies})
    if result:
        raise ValueError("Custodian policy schema rejected release")
    collection = PolicyCollection.from_data({"policies": policies}, Config.empty(region="ap-south-1"))
    for item in collection:
        item.validate()
    return policies


def validate_local(directory):
    return validate_files({name: (Path(directory) / name).read_bytes() for name in FILES})


def validate_reference(manifest, prefix):
    if not isinstance(manifest, dict) or manifest.get("runtime_version") != version("c7n"):
        raise ValueError("Incompatible policy runtime")
    release = manifest.get("release_id", "")
    if not SAFE_ID.fullmatch(release) or set(manifest.get("files", {})) != set(FILES):
        raise ValueError("Invalid release manifest")
    for name, entry in manifest["files"].items():
        if (entry.get("key") != f"{prefix}releases/{release}/{name}"
                or not entry.get("version_id") or entry["version_id"] == "null"
                or not re.fullmatch(r"[0-9a-f]{64}", entry.get("sha256", ""))):
            raise ValueError("Invalid policy object reference")


def fetch_files(store, manifest):
    validate_reference(manifest, store.settings.policy_prefix)
    files = {}
    for name, entry in manifest["files"].items():
        body, actual_version = store.read(entry["key"], entry["version_id"])
        if actual_version != entry["version_id"] or digest(body) != entry["sha256"]:
            raise ValueError("Policy integrity check failed")
        files[name] = body
    validate_files(files)
    return files


def select_release(store, run):
    selection_key = run.prefix + "policy-selection.json"
    selected, _ = store.get_json(selection_key, optional=True)
    if selected is None:
        manifest, manifest_version = store.get_json(store.settings.policy_prefix + "active.json")
        if not manifest_version or manifest_version == "null":
            raise ValueError("Policy bucket must be versioned")
        validate_reference(manifest, store.settings.policy_prefix)
        selected = {"manifest": manifest, "manifest_version": manifest_version}
        try:
            store.put_json(selection_key, selected, immutable=True)
        except ClientError as exc:
            if error_code(exc) not in {"PreconditionFailed", "ConditionalRequestConflict", "412", "409"}:
                raise
            selected, _ = store.get_json(selection_key)
    return selected, fetch_files(store, selected["manifest"])
