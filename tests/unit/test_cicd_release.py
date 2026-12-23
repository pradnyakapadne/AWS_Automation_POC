import base64
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import yaml

from scripts.cicd_release import (
    POC, REGION, PrivateStore, ReleaseError, image_uri, sha256, validate_plan,
)


ACCOUNT = "123456789012"
DIGEST = "sha256:" + "a" * 64
ZIP_HASH = sha256(b"synthetic ZIP")
ROOT = Path(__file__).resolve().parents[2]


def release_plan(stack):
    target = "scanner" if stack == "engine" else "reporter"
    before = {
        "id": f"{POC}-{target}", "function_name": f"{POC}-{target}",
        "package_type": "Image" if stack == "engine" else "Zip",
        "environment": [{"variables": {"ENABLE_OWNER_TAG_WRITE": "false"}}],
        "role": f"arn:aws:iam::{ACCOUNT}:role/{POC}-{target}",
    }
    after = copy.deepcopy(before)
    if stack == "engine":
        before["image_uri"] = image_uri(ACCOUNT, "sha256:" + "b" * 64)
        after["image_uri"] = image_uri(ACCOUNT, DIGEST)
    else:
        before["filename"] = "C:/example/build/reporter.zip"
        after["filename"] = "/example/build/reporter.zip"
        before["source_code_hash"] = "old-hash"
        after["source_code_hash"] = base64.b64encode(bytes.fromhex(ZIP_HASH)).decode()
    return {
        "variables": {name: {"value": value} for name, value in
                      {"account_id": ACCOUNT, "region": REGION, "poc_id": POC}.items()},
        "resource_changes": [{
            "mode": "managed", "address": f"aws_lambda_function.{target}",
            "change": {"actions": ["update"], "before": before, "after": after,
                       "after_unknown": {"last_modified": True}},
        }],
    }


class ReleaseGuardTests(unittest.TestCase):
    def validate(self, plan, stack="engine", digest=DIGEST, zip_hash=ZIP_HASH):
        return validate_plan(plan, stack, ACCOUNT, digest, zip_hash)

    def test_exact_scanner_and_reporter_updates(self):
        self.assertEqual(self.validate(release_plan("engine")), "aws_lambda_function.scanner")
        self.assertEqual(self.validate(release_plan("common"), "common"), "aws_lambda_function.reporter")

    def test_reject_wrong_account_region_and_package(self):
        for name, value in [("account_id", "999999999999"), ("region", "us-east-1"), ("poc_id", "another-poc")]:
            with self.subTest(name=name):
                plan = release_plan("engine")
                plan["variables"][name]["value"] = value
                with self.assertRaises(ReleaseError):
                    self.validate(plan)
        with self.assertRaises(ReleaseError):
            self.validate(release_plan("engine"), digest="sha256:" + "c" * 64)
        with self.assertRaises(ReleaseError):
            self.validate(release_plan("common"), "common", zip_hash="c" * 64)

    def test_reject_non_code_changes(self):
        for address in ["aws_scheduler_schedule.eod", "aws_iam_role_policy.owner_write",
                        "aws_instance.fixture", "aws_lambda_function.reporter"]:
            with self.subTest(address=address):
                plan = release_plan("engine")
                plan["resource_changes"].append({"address": address, "mode": "managed",
                                                 "change": {"actions": ["update"]}})
                with self.assertRaises(ReleaseError):
                    self.validate(plan)
        for actions in [["create"], ["delete"], ["delete", "create"], ["no-op"]]:
            with self.subTest(actions=actions):
                plan = release_plan("engine")
                plan["resource_changes"][0]["change"]["actions"] = actions
                with self.assertRaises(ReleaseError):
                    self.validate(plan)

    def test_reject_lambda_configuration_changes_and_unknowns(self):
        for field, value in [("role", "other-role"), ("timeout", 900),
                             ("environment", [{"variables": {"ENABLE_OWNER_TAG_WRITE": "true"}}])]:
            with self.subTest(field=field):
                plan = release_plan("engine")
                plan["resource_changes"][0]["change"]["after"][field] = value
                with self.assertRaises(ReleaseError):
                    self.validate(plan)
        plan = release_plan("engine")
        plan["resource_changes"][0]["change"]["after_unknown"]["environment"] = True
        with self.assertRaises(ReleaseError):
            self.validate(plan)

    def test_reject_drift_incomplete_and_deferred_changes(self):
        for key, value in [("resource_drift", [{"change": {"actions": ["update"]}}]),
                           ("output_changes", {"schedule_enabled": {"actions": ["update"]}}),
                           ("complete", False), ("deferred_changes", [{}])]:
            with self.subTest(key=key):
                plan = release_plan("engine")
                plan[key] = value
                with self.assertRaises(ReleaseError):
                    self.validate(plan)

    def test_private_store_uses_version_and_checksum(self):
        session = MagicMock()
        store = PrivateStore(session, ACCOUNT)
        store.client.get_object.return_value = {"VersionId": "v1", "Body": MagicMock()}
        store.client.get_object.return_value["Body"].read.return_value = b"private synthetic"
        descriptor = {"key": "plans/engine/10-1/release.tfplan", "version": "v1",
                      "sha256": sha256(b"private synthetic")}
        self.assertEqual(store.pinned(descriptor, descriptor["key"]), b"private synthetic")
        store.client.get_object.assert_called_once_with(Bucket=store.bucket, Key=descriptor["key"],
                                                       VersionId="v1", ExpectedBucketOwner=ACCOUNT)
        descriptor["sha256"] = "a" * 64
        with self.assertRaises(ReleaseError):
            store.pinned(descriptor, descriptor["key"])

    def test_workflows_separate_offline_and_protected_aws_jobs(self):
        workflows = ROOT / ".github" / "workflows"
        validation = yaml.load((workflows / "local-validation.yml").read_text(), Loader=yaml.BaseLoader)
        self.assertIn("pull_request", validation["on"])
        self.assertIn("push", validation["on"])
        self.assertNotIn("id-token", (workflows / "local-validation.yml").read_text())
        for filename, environment in [
            ("image-release.yml", "poc-image-publish"),
            ("policy-release.yml", "poc-policy-publish"),
            ("terraform-plan.yml", "poc-terraform-plan"),
            ("terraform-apply.yml", "poc-terraform-apply"),
        ]:
            with self.subTest(workflow=filename):
                workflow = yaml.load((workflows / filename).read_text(), Loader=yaml.BaseLoader)
                self.assertEqual(set(workflow["on"]), {"workflow_dispatch"})
                jobs = [job for job in workflow["jobs"].values() if job.get("environment")]
                self.assertEqual(len(jobs), 1)
                job = jobs[0]
                self.assertEqual(job["environment"], environment)
                self.assertEqual(job["permissions"]["id-token"], "write")
                self.assertIn("AWS_RELEASE_ENABLED", job["if"])
                self.assertIn("approval_reference", job["if"])
                for step in job["steps"]:
                    if "uses" in step:
                        self.assertRegex(step["uses"], r"@[0-9a-f]{40}$")
                self.assertNotIn("actions/upload-artifact", json.dumps(job))


if __name__ == "__main__":
    unittest.main()
