"""Validate locally or publish a reviewed immutable S3 policy release."""
import argparse
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import boto3
from src.shared.policies import FILES, digest, validate_files, fetch_files
from src.shared.runtime import Settings, Store, SDK_CONFIG


def activate_manifest(store, manifest, *, initial=False):
    fetch_files(store, manifest)
    active_key = store.settings.policy_prefix + "active.json"
    active_version = store.put_json(active_key, manifest, immutable=initial)
    if not active_version or active_version == "null":
        raise RuntimeError("Active manifest was not versioned")
    pinned_manifest, read_version = store.get_json(active_key, active_version)
    current_manifest, current_version = store.get_json(active_key)
    if (pinned_manifest != manifest or current_manifest != manifest
            or read_version != active_version or current_version != active_version):
        raise RuntimeError("Active policy release verification failed")
    fetch_files(store, pinned_manifest)
    return active_version


def rollback(store, manifest_version):
    key = store.settings.policy_prefix + "active.json"
    manifest, selected_version = store.get_json(key, manifest_version)
    if selected_version != manifest_version:
        raise RuntimeError("Selected manifest version could not be verified")
    active_version = activate_manifest(store, manifest)
    print(f"Activated release {manifest['release_id']}, manifest version {active_version}")
    return manifest, active_version


def publish(store, directory, revision, *, initial=False):
    files = {name: (directory / name).read_bytes() for name in FILES}
    policies = validate_files(files)
    release = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:12]
    manifest = {"release_id": release, "runtime_version": version("c7n"),
                "source_revision": revision, "policy_names": [policy["name"] for policy in policies],
                "files": {}}
    for name, content in files.items():
        key = f"{store.settings.policy_prefix}releases/{release}/{name}"
        object_version = store.put(key, content, "application/yaml", immutable=True)
        if not object_version or object_version == "null":
            raise RuntimeError("S3 bucket versioning is required")
        manifest["files"][name] = {"key": key, "version_id": object_version, "sha256": digest(content)}
    active_version = activate_manifest(store, manifest, initial=initial)
    print(f"Published release {release}, active manifest version {active_version}")
    return manifest, active_version


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["validate", "publish", "rollback"])
    parser.add_argument("--directory", type=Path, default=Path("policies"))
    parser.add_argument("--revision", help="Git revision or reviewed source hash")
    parser.add_argument("--manifest-version")
    parser.add_argument("--initial", action="store_true", help="Activate only if active.json does not yet exist")
    parser.add_argument("--require-active-runtime", action="store_true",
                        help="Require the current active release to match the installed Custodian runtime")
    parser.add_argument("--account")
    parser.add_argument("--bucket")
    parser.add_argument("--poc")
    parser.add_argument("--profile")
    parser.add_argument("--approved", action="store_true", help="Use only for an individually approved AWS publication")
    args = parser.parse_args()
    if args.command == "validate":
        count = len(validate_files({name: (args.directory / name).read_bytes() for name in FILES}))
        print(f"Validated {count} action-free policies")
        return
    if not args.approved or not all([args.account, args.bucket, args.poc]):
        parser.error("AWS publication requires explicit approval and the account, bucket and POC")
    settings = Settings(args.account, args.poc, args.bucket)
    session = boto3.Session(profile_name=args.profile, region_name=settings.region)
    if session.client("sts", config=SDK_CONFIG).get_caller_identity()["Account"] != settings.account:
        raise PermissionError("Incorrect account")
    store = Store(session.client("s3", config=SDK_CONFIG), settings)
    if args.require_active_runtime:
        active, active_version = store.get_json(settings.policy_prefix + "active.json")
        if (not active_version or active_version == "null"
                or not isinstance(active, dict) or active.get("runtime_version") != version("c7n")):
            raise RuntimeError("Active policy and publisher runtime versions must match")
        fetch_files(store, active)
    if args.command == "publish":
        if not args.revision:
            parser.error("Record the reviewed Git revision or source hash")
        publish(store, args.directory, args.revision, initial=args.initial)
    else:
        if not args.manifest_version:
            parser.error("Select a previous active manifest version")
        rollback(store, args.manifest_version)


if __name__ == "__main__":
    main()
