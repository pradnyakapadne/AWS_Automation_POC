"""Prepare and apply separately approved, versioned, code-only Terraform plans.

Raw Terraform output and private variable files must never enter Actions logs.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import boto3


ROOT = Path(__file__).resolve().parents[1]
REGION = "ap-south-1"
POC = "custodian-poc"
REPOSITORY = "pradnyakapadne/AWS_Automation_Resources_POC"
TARGETS = {"common": "reporter", "engine": "scanner"}
COMPUTED_CODE_FIELDS = {
    "code_sha256", "last_modified", "qualified_arn", "qualified_invoke_arn",
    "source_code_size", "version", "signing_job_arn", "signing_profile_version_arn",
}


class ReleaseError(Exception):
    """A safe-to-display error that contains no private Terraform values."""


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def image_uri(account, digest):
    require(isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest),
            "Supply an exact ECR SHA-256 digest.")
    return f"{account}.dkr.ecr.{REGION}.amazonaws.com/{POC}/scanner@{digest}"


def has_unknown(value):
    if isinstance(value, dict):
        return any(has_unknown(item) for item in value.values())
    if isinstance(value, list):
        return any(has_unknown(item) for item in value)
    return value is True


def validate_plan(plan, stack, account, digest=None, zip_hash=None):
    """Reject anything except an in-place package update on the expected Lambda."""
    variables = plan.get("variables", {})
    for key, expected in {"account_id": account, "region": REGION, "poc_id": POC}.items():
        require(variables.get(key, {}).get("value") == expected,
                "Plan account, region or POC does not match.")
    require(not plan.get("errored") and plan.get("complete", True) and plan.get("applyable", True),
            "Plan is incomplete or cannot be applied.")
    require(not plan.get("deferred_changes"), "Deferred changes are prohibited.")
    require(not any(item["change"]["actions"] != ["no-op"]
                    for item in plan.get("resource_drift", [])),
            "Resource drift must be reviewed before a code release.")
    require(all(output.get("actions") == ["no-op"]
                for output in plan.get("output_changes", {}).values()),
            "Infrastructure output changes require separate review.")
    target = TARGETS[stack]
    changes = [item for item in plan.get("resource_changes", [])
               if item["change"]["actions"] != ["no-op"]]
    require(len(changes) == 1, "Exactly one Lambda code update is required.")
    resource = changes[0]
    change = resource["change"]
    require(resource["address"] == f"aws_lambda_function.{target}"
            and resource.get("mode") == "managed"
            and change["actions"] == ["update"], "Unexpected resource or action in plan.")
    before, after = change["before"], change["after"]
    require(isinstance(before, dict) and isinstance(after, dict), "Existing Lambda is required.")
    expected_name = f"{POC}-{target}"
    require(before.get("function_name") == expected_name == after.get("function_name")
            and before.get("id") == expected_name,
            "Plan must target the existing POC Lambda.")
    code_fields = {"image_uri"} if stack == "engine" else {"filename", "source_code_hash"}
    allowed = code_fields | COMPUTED_CODE_FIELDS
    for key in before.keys() | after.keys():
        require(key in allowed or before.get(key) == after.get(key),
                "Lambda configuration change is prohibited in a code release.")
    for key, value in change.get("after_unknown", {}).items():
        require(key in COMPUTED_CODE_FIELDS or not has_unknown(value),
                "Unverified configuration or package value in plan.")
    if stack == "engine":
        require(before.get("package_type") == after.get("package_type") == "Image"
                and after.get("image_uri") == image_uri(account, digest),
                "Scanner image must match the approved digest.")
    else:
        require(isinstance(zip_hash, str) and re.fullmatch(r"[0-9a-f]{64}", zip_hash),
                "Reporter package checksum is required.")
        require(before.get("package_type") == after.get("package_type") == "Zip"
                and str(after.get("filename", "")).replace("\\", "/").endswith("/build/reporter.zip")
                and after.get("source_code_hash") == base64.b64encode(bytes.fromhex(zip_hash)).decode(),
                "Reporter package must match the approved ZIP.")
    return resource["address"]


def terraform(stack, *args, codes=(0,)):
    """Suppress potentially sensitive stdout and stderr, including on failures."""
    result = subprocess.run(["terraform", f"-chdir={ROOT / 'infra' / stack}", *args],
                            capture_output=True, check=False, env={
                                **{key: value for key, value in os.environ.items()
                                   if not key.startswith(("TF_VAR_", "TF_CLI_ARGS", "TF_LOG"))},
                                "TF_IN_AUTOMATION": "true", "CHECKPOINT_DISABLE": "1",
                            })
    require(result.returncode in codes, f"Terraform {args[0]} failed (exit {result.returncode}). "
            "Investigate privately before retrying.")
    return result


class PrivateStore:
    def __init__(self, session, account):
        self.client = session.client("s3", region_name=REGION)
        self.account = account
        self.bucket = f"{POC}-{account}-{REGION}-cicd-state"

    def get(self, key, version=None):
        kwargs = {"Bucket": self.bucket, "Key": key, "ExpectedBucketOwner": self.account}
        if version:
            kwargs["VersionId"] = version
        response = self.client.get_object(**kwargs)
        content = response["Body"].read()
        actual = response.get("VersionId")
        require(actual and actual != "null" and (version is None or version == actual),
                "Versioned private object required.")
        return content, actual

    def put(self, key, content):
        response = self.client.put_object(Bucket=self.bucket, Key=key, Body=content,
                                          ExpectedBucketOwner=self.account, IfNoneMatch="*",
                                          ServerSideEncryption="AES256")
        version = response.get("VersionId")
        require(version and version != "null", "Private storage must have versioning enabled.")
        fetched, fetched_version = self.get(key, version)
        require(fetched == content and fetched_version == version, "Private object verification failed.")
        return {"key": key, "version": version, "sha256": sha256(content)}

    def pinned(self, descriptor, expected_key):
        require(descriptor["key"] == expected_key and descriptor.get("version"),
                "Unexpected private object reference.")
        content, _ = self.get(expected_key, descriptor["version"])
        require(sha256(content) == descriptor["sha256"], "Private object checksum mismatch.")
        return content


def approved_context(args):
    require(args.approved and args.approval_reference.strip(), "Individual approval is required.")
    require(re.fullmatch(r"[0-9]{12}", args.account or "") and args.account != "000000000000",
            "Supply the approved account.")
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_REF") == "refs/heads/main"
            and os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
            and re.fullmatch(r"[0-9a-f]{40}", args.revision or "")
            and os.environ.get("GITHUB_SHA") == args.revision,
            "The release must use the reviewed main-branch revision.")
    session = boto3.Session(region_name=REGION)
    identity = session.client("sts", region_name=REGION).get_caller_identity()
    require(identity["Account"] == args.account
            and identity["Arn"].startswith(f"arn:aws:sts::{args.account}:assumed-role/{POC}-ci-tf-{args.command}/"),
            "Incorrect AWS account or CI release role.")
    return session


def init_backend(args, store):
    stack_path = ROOT / "infra" / args.stack
    local_state = stack_path / "terraform.tfstate"
    require(not local_state.exists(), "Existing local state requires an approved operator migration.")
    state_key = f"state/{args.stack}.tfstate"
    state_bytes, _ = store.get(state_key)
    state = json.loads(state_bytes)
    require(state.get("lineage") and any(
        resource.get("mode") == "managed" and resource.get("type") == "aws_lambda_function"
        and resource.get("name") == TARGETS[args.stack]
        and any(instance.get("attributes", {}).get("id") == f"{POC}-{TARGETS[args.stack]}"
                for instance in resource.get("instances", []))
        for resource in state.get("resources", [])
    ), "Remote state does not contain the previously deployed Lambda.")
    backend = stack_path / "backend.tf"
    require(not backend.exists() or backend.read_bytes() == (stack_path / "backend.tf.example").read_bytes(),
            "Unexpected backend configuration.")
    shutil.copyfile(stack_path / "backend.tf.example", backend)
    terraform(args.stack, "init", "-reconfigure", "-input=false", "-lockfile=readonly",
              f"-backend-config=bucket={store.bucket}", f"-backend-config=key={state_key}",
              f"-backend-config=region={REGION}", "-backend-config=use_lockfile=true",
              "-backend-config=encrypt=true")
    require(terraform(args.stack, "workspace", "show").stdout.strip() == b"default",
            "Only the default state workspace is supported.")


def configuration(args, store, path, digest, descriptor=None):
    key = f"config/{args.stack}.tfvars.json"
    content, version = store.get(key)
    actual = {"key": key, "version": version, "sha256": sha256(content)}
    require(descriptor is None or descriptor == actual, "Private configuration changed after review.")
    config = json.loads(content)
    require(config.get("account_id") == args.account and config.get("poc_id") == POC
            and config.get("region", REGION) == REGION, "Private configuration boundary mismatch.")
    if args.stack == "engine":
        config["image_uri"] = image_uri(args.account, digest)
    path.write_text(json.dumps(config), encoding="utf-8")
    return actual


def show_plan(stack, plan_path):
    return json.loads(terraform(stack, "show", "-json", str(plan_path)).stdout)


def summarize(message):
    print(message)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            summary.write(message + "\n")


def verify_image(session, account, digest):
    image_uri(account, digest)
    ecr = session.client("ecr", region_name=REGION)
    response = ecr.describe_images(registryId=account, repositoryName=f"{POC}/scanner",
                                   imageIds=[{"imageDigest": digest}])
    require(len(response["imageDetails"]) == 1
            and response["imageDetails"][0]["imageDigest"] == digest,
            "Approved scanner digest is unavailable.")


def plan_release(args, store, session, temp):
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(run_id.isdecimal() and attempt.isdecimal(), "Invalid release run identifier.")
    prefix = f"plans/{args.stack}/{run_id}-{attempt}"
    zip_path = ROOT / "build" / "reporter.zip"
    zip_content = zip_path.read_bytes() if args.stack == "common" else None
    digest = args.image_digest if args.stack == "engine" else None
    if args.stack == "common":
        require(not args.image_digest, "Image digest is applicable only to the engine.")
    else:
        verify_image(session, args.account, digest)
    config_path = temp / "private.tfvars.json"
    config = configuration(args, store, config_path, digest)
    plan_path = temp / "release.tfplan"
    result = terraform(args.stack, "plan", "-input=false", "-no-color", "-lock-timeout=60s",
                       "-detailed-exitcode", f"-var-file={config_path}", f"-out={plan_path}", codes=(0, 2))
    require(result.returncode == 2, "No changes. No apply is required.")
    target = validate_plan(show_plan(args.stack, plan_path), args.stack, args.account,
                           digest, sha256(zip_content) if zip_content else None)
    manifest = {
        "stack": args.stack, "account": args.account, "region": REGION, "revision": args.revision,
        "approval_reference": args.approval_reference,
        "target": target, "image_digest": digest, "config": config,
        "plan": store.put(f"{prefix}/release.tfplan", plan_path.read_bytes()),
    }
    if zip_content is not None:
        manifest["reporter"] = store.put(f"{prefix}/reporter.zip", zip_content)
    descriptor = store.put(f"{prefix}/manifest.json", json.dumps(manifest, sort_keys=True).encode())
    summarize("Reviewed scope: one in-place Lambda package update; configuration preserved.\n"
              f"Target: {target}\nRevision: {args.revision}\n"
              f"Manifest key: {descriptor['key']}\nManifest version: {descriptor['version']}\n"
              f"Plan SHA256: {manifest['plan']['sha256']}\n"
              f"Package: {digest or manifest['reporter']['sha256']}")


def apply_release(args, store, session, temp):
    key = args.manifest_key or ""
    require(re.fullmatch(rf"plans/{args.stack}/[0-9]+-[0-9]+/manifest\.json", key)
            and args.manifest_version and re.fullmatch(r"[0-9a-f]{64}", args.plan_sha256 or ""),
            "Select the exact reviewed manifest version and SHA-256.")
    prefix = key.rsplit("/", 1)[0]
    content, _ = store.get(key, args.manifest_version)
    manifest = json.loads(content)
    require(all(manifest.get(key) == value for key, value in {
        "stack": args.stack, "account": args.account, "region": REGION, "revision": args.revision,
        "target": f"aws_lambda_function.{TARGETS[args.stack]}",
    }.items()) and manifest["plan"]["sha256"] == args.plan_sha256,
            "Manifest does not match the reviewed release.")
    plan_path = temp / "release.tfplan"
    plan_path.write_bytes(store.pinned(manifest["plan"], f"{prefix}/release.tfplan"))
    zip_hash = None
    if args.stack == "common":
        zip_content = store.pinned(manifest["reporter"], f"{prefix}/reporter.zip")
        zip_hash = sha256(zip_content)
        zip_path = ROOT / "build" / "reporter.zip"
        zip_path.parent.mkdir(exist_ok=True)
        zip_path.write_bytes(zip_content)
    config_path = temp / "private.tfvars.json"
    digest = manifest["image_digest"]
    if args.stack == "engine":
        verify_image(session, args.account, digest)
    configuration(args, store, config_path, digest, manifest["config"])
    # Reject live drift and let Terraform reject a saved plan with an outdated state serial.
    drift = terraform(args.stack, "plan", "-refresh-only", "-input=false", "-no-color",
                      "-lock-timeout=60s", "-detailed-exitcode", f"-var-file={config_path}", codes=(0, 2))
    require(drift.returncode == 0, "Live state drift requires a new reviewed plan.")
    validate_plan(show_plan(args.stack, plan_path), args.stack, args.account, digest, zip_hash)
    terraform(args.stack, "apply", "-input=false", "-no-color", "-lock-timeout=60s", str(plan_path))
    client = session.client("lambda", region_name=REGION)
    name = f"{POC}-{TARGETS[args.stack]}"
    client.get_waiter("function_updated_v2").wait(FunctionName=name)
    function = client.get_function(FunctionName=name)
    require(function["Configuration"]["State"] == "Active"
            and function["Configuration"]["LastUpdateStatus"] == "Successful",
            "Lambda code update requires operator reconciliation.")
    if args.stack == "engine":
        require(function["Code"]["ResolvedImageUri"] == image_uri(args.account, digest),
                "Deployed scanner digest differs.")
    else:
        require(function["Configuration"]["CodeSha256"] == base64.b64encode(bytes.fromhex(zip_hash)).decode(),
                "Deployed reporter package differs.")
    result = terraform(args.stack, "plan", "-input=false", "-no-color", "-lock-timeout=60s",
                       "-detailed-exitcode", f"-var-file={config_path}", codes=(0, 2))
    require(result.returncode == 0, "Post-apply reconciliation found outstanding changes.")
    summarize(f"Verified {name} package and Terraform convergence for revision {args.revision}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "apply"])
    parser.add_argument("--stack", choices=TARGETS, required=True)
    parser.add_argument("--account", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--approval-reference", required=True)
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--image-digest")
    parser.add_argument("--manifest-key")
    parser.add_argument("--manifest-version")
    parser.add_argument("--plan-sha256")
    args = parser.parse_args()
    try:
        session = approved_context(args)
        store = PrivateStore(session, args.account)
        if args.command == "apply" and args.stack == "common":
            # The exact ZIP is retrieved before any Terraform command requiring it.
            require(args.manifest_key and args.manifest_version, "Select a reviewed manifest.")
        init_backend(args, store)
        with tempfile.TemporaryDirectory(prefix="poc-release-") as directory:
            if args.command == "plan":
                plan_release(args, store, session, Path(directory))
            else:
                apply_release(args, store, session, Path(directory))
    except ReleaseError as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        # SDK/JSON/OS errors can include email addresses, state, paths or credentials.
        parser.exit(1, f"Release failed ({type(error).__name__}). Review privately before retrying.\n")


if __name__ == "__main__":
    main()
