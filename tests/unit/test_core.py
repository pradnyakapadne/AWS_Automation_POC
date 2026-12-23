"""Offline regression tests: no AWS credentials or network calls."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch, call
from importlib.metadata import version

from botocore.exceptions import ClientError

from src.shared.runtime import Settings, Run, json_bytes
from src.shared.policies import validate_files, select_release, digest, FILES
from src.scanner.records import normalize, owner_status, mapped_owner
from src.scanner.history import event_records
from src.scanner.inventory import collection
from src.scanner.tagging import apply_owner
from src.reporter.costs import estimate
from src.reporter.render import render
from src.reporter.delivery import send_once
from src.reporter.handler import failure_manifest, handler as report_handler
from scripts.publish_policies import publish, rollback

os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
ROOT = Path(__file__).resolve().parents[2]
SETTINGS = Settings("123456789012", "demo-poc", "example-demo-bucket")
TIMESTAMP = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
RUN = Run.parse({"mode": "manual", "run_id": "offline-demo", "as_of": TIMESTAMP.isoformat()}, SETTINGS)
EMAIL = "owner@example.invalid"
PRINCIPAL = "arn:aws:iam::123456789012:user/demo"
RATES = json.loads((ROOT / "examples/rates.synthetic.json").read_text())


def policies():
    return {name: (ROOT / "policies" / name).read_bytes() for name in FILES}


def synthetic_inventory():
    return {
        "EC2": {"i-001": {"InstanceId": "i-001", "State": {"Name": "running"},
                         "InstanceType": "t3.micro", "PlatformDetails": "Linux/UNIX",
                         "Tags": [{"Key": "Name", "Value": "<demo&name>"}]},
                "i-002": {"InstanceId": "i-002", "State": {"Name": "stopped"},
                          "Tags": [{"Key": "owner", "Value": EMAIL}]}},
        "EBS": {"vol-001": {"VolumeId": "vol-001", "Size": 8, "VolumeType": "gp3",
                            "Iops": 3000, "Throughput": 125, "State": "available",
                            "Attachments": [], "CreateTime": TIMESTAMP,
                            "Tags": [{"Key": "owner", "Value": EMAIL}]}},
        "EIP": {"eipalloc-001": {"AllocationId": "eipalloc-001", "PublicIpv4Pool": "amazon"}}
    }


class FakeStore:
    settings = SETTINGS

    def __init__(self):
        self.items = {}
        self.current = {}
        self.count = 0

    def put_json(self, key, data, immutable=False):
        if immutable and key in self.current:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        return self.put(key, json_bytes(data))

    def put(self, key, data, *args, immutable=False):
        if immutable and key in self.current:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.count += 1
        version_id = str(self.count)
        self.items[(key, version_id)] = data
        self.current[key] = version_id
        return version_id

    def read(self, key, version_id=None, optional=False):
        if optional and key not in self.current:
            return None, None
        version_id = version_id or self.current[key]
        return self.items[(key, version_id)], version_id

    def get_json(self, key, version_id=None, optional=False):
        content, version_id = self.read(key, version_id, optional)
        return (json.loads(content) if content is not None else None), version_id


def release(store, name, files):
    manifest = {"release_id": name, "runtime_version": version("c7n"), "files": {}}
    for filename, data in files.items():
        key = f"{SETTINGS.policy_prefix}releases/{name}/{filename}"
        version_id = store.put(key, data)
        manifest["files"][filename] = {"key": key, "version_id": version_id, "sha256": digest(data)}
    store.put_json(SETTINGS.policy_prefix + "active.json", manifest)
    return manifest


class PolicyTests(unittest.TestCase):
    def test_rollback_verifies_selected_and_new_active_manifest(self):
        store = FakeStore()
        first, first_version = publish(store, ROOT / "policies", "first-revision")
        second, second_version = publish(store, ROOT / "policies", "second-revision")
        key = SETTINGS.policy_prefix + "active.json"
        restored, restored_version = rollback(store, first_version)
        self.assertEqual(restored, first)
        self.assertEqual(store.get_json(key), (first, restored_version))
        self.assertNotIn(restored_version, (first_version, second_version))
        self.assertEqual(store.get_json(key, second_version), (second, second_version))

    def test_initial_publication_verifies_manifest_and_preserves_active_version(self):
        store = FakeStore()
        manifest, manifest_version = publish(store, ROOT / "policies", "synthetic-revision", initial=True)
        key = SETTINGS.policy_prefix + "active.json"
        self.assertEqual(store.get_json(key), (manifest, manifest_version))
        self.assertEqual(set(manifest["files"]), set(FILES))
        self.assertEqual(len(manifest["policy_names"]), 9)
        with self.assertRaises(ClientError):
            publish(store, ROOT / "policies", "other-revision", initial=True)
        self.assertEqual(store.get_json(key), (manifest, manifest_version))

    def test_schema_and_guards(self):
        self.assertEqual(len(validate_files(policies())), 9)
        bad = policies()
        bad["ec2.yml"] += b"\n    actions: [stop]\n"
        with self.assertRaises(ValueError):
            validate_files(bad)
        bad = policies()
        bad["ebs.yml"] = b"policies: []"
        with self.assertRaises(ValueError):
            validate_files(bad)

    def test_manifest_pinned_to_run(self):
        store = FakeStore()
        original = policies()
        release(store, "first", original)
        selection, files = select_release(store, RUN)
        self.assertEqual(files, original)
        self.assertEqual(selection["manifest"]["release_id"], "first")
        release(store, "second", original)
        self.assertEqual(select_release(store, RUN)[0]["manifest"]["release_id"], "first")
        new_run = Run.parse({"mode": "manual", "as_of": RUN.as_of.isoformat(), "run_id": "new"}, SETTINGS)
        self.assertEqual(select_release(store, new_run)[0]["manifest"]["release_id"], "second")

    def test_invalid_or_missing_release_fails(self):
        store = FakeStore()
        with self.assertRaises(KeyError):
            select_release(store, RUN)
        manifest = release(store, "first", policies())
        item = manifest["files"]["ec2.yml"]
        store.items[(item["key"], item["version_id"])] = b"tampered"
        with self.assertRaises(ValueError):
            select_release(store, RUN)

    def test_custodian_filters_on_synthetic_data(self):
        definitions = validate_files(policies())
        with tempfile.TemporaryDirectory() as temp:
            actual = {p.name: p for p in collection(definitions, SETTINGS, temp)}
            raw = synthetic_inventory()
            for name, kind, expected in [("ec2-running", "EC2", 1), ("ec2-owner-missing", "EC2", 1),
                                         ("ebs-unattached", "EBS", 1), ("eip-unassociated", "EIP", 1)]:
                result = actual[name].resource_manager.filter_resources(list(raw[kind].values()))
                self.assertEqual(len(result), expected)


class LogicTests(unittest.TestCase):
    def test_run_time_boundary(self):
        event = {"mode": "scheduled", "scheduled_time": "2026-12-20T18:30:00Z"}
        run = Run.parse(event, SETTINGS)
        self.assertEqual(run.date, "2026-12-21")
        self.assertEqual(run.run_id, Run.parse(event, SETTINGS).run_id)
        with self.assertRaises(ValueError):
            Run.parse({"mode": "manual", "run_id": "../bad", "as_of": TIMESTAMP.isoformat()}, SETTINGS)
        with self.assertRaises(ValueError):
            Settings(SETTINGS.account, SETTINGS.poc, SETTINGS.bucket, region="us-east-1")

    def test_cloudtrail_success_and_conflicting_identity(self):
        item = {"eventName": "RunInstances", "eventSource": "ec2.amazonaws.com",
                "recipientAccountId": SETTINGS.account, "awsRegion": SETTINGS.region,
                "eventTime": TIMESTAMP.isoformat(), "userIdentity": {"arn": PRINCIPAL},
                "responseElements": {"instancesSet": {"items": [
                    {"instanceId": "i-001"}, {"instanceId": "i-002"}]}}}
        records = event_records({"CloudTrailEvent": json.dumps(item)}, SETTINGS.account, SETTINGS.region)
        self.assertEqual(len(records), 2)
        self.assertEqual(mapped_owner(records[0][2], {PRINCIPAL: EMAIL}, {EMAIL}), EMAIL)
        item["errorCode"] = "Denied"
        self.assertEqual(event_records({"CloudTrailEvent": json.dumps(item)}, SETTINGS.account, SETTINGS.region), [])
        self.assertIsNone(mapped_owner({"principals": [PRINCIPAL, "other"]},
                                       {PRINCIPAL: EMAIL, "other": "other@example.invalid"}, set()))
        self.assertEqual(owner_status(" ", set())[0], "missing")
        self.assertEqual(owner_status("invalid", set())[0], "invalid")

    def test_normalization_cost_and_html(self):
        rows, errors = normalize(synthetic_inventory(), {},
                                 {"EC2/i-001": {"created_at_utc": TIMESTAMP.isoformat(), "principals": [PRINCIPAL]}},
                                 SETTINGS, RUN, TIMESTAMP, {EMAIL}, {PRINCIPAL: EMAIL}, {}, Mock())
        self.assertFalse(errors)
        self.assertEqual(len(rows), 4)
        running = next(row for row in rows if row["resource_id"] == "i-001")
        self.assertEqual(running["created_today"], "yes")
        self.assertEqual(running["proposed_owner"], EMAIL)
        self.assertEqual(estimate(dict(running), RATES)["projected_24h_usd"], "0.2496")
        manifest = failure_manifest(SETTINGS, RUN, "Synthetic")
        manifest.update(status="PARTIAL", record_count=len(rows), policy_release="local-example")
        report, subject, html, plain = render(manifest, rows, RATES, SETTINGS.alias)
        self.assertIn("PARTIAL", subject)
        self.assertIn("&lt;demo&amp;name&gt;", html)
        self.assertNotIn("<demo&name>", html)
        self.assertAlmostEqual(float(report["known_24h_usd"]), 0.39093333)
        self.assertIn("Weekend", plain)
        self.assertIsNone(estimate(dict(running, instance_type="unknown"), RATES)["hourly_cost_usd"])

    def test_existing_owner_preserved(self):
        row = {"resource_type": "EC2", "resource_id": "i-001", "owner": None,
               "poc_id": SETTINGS.poc, "proposed_owner": EMAIL}
        existing = {"InstanceId": "i-001", "State": {"Name": "running"},
                    "Tags": [{"Key": "poc_id", "Value": SETTINGS.poc}, {"Key": "owner", "Value": "invalid"}]}
        with patch("src.scanner.tagging.describe", return_value=existing), tempfile.TemporaryDirectory() as temp:
            apply_owner(row, Mock(), SETTINGS, temp, True, {EMAIL})
        self.assertEqual(row["tag_action"], "skipped")
        self.assertEqual(row["tag_reason"], "resource-changed")


class DeliveryTests(unittest.TestCase):
    def test_deferred_email_generates_evidence_without_ses_permission(self):
        manifest = failure_manifest(SETTINGS, RUN, "Synthetic")
        manifest.update(status="COMPLETE", record_count=0, errors=[])
        store, session = Mock(), Mock()
        store.get_json.side_effect = [(manifest, "v1"), ([], "v1")]
        with patch.dict(os.environ, {"EMAIL_DELIVERY_ENABLED": "false",
                                     "RATES_FILE": str(ROOT / "examples/rates.synthetic.json")}), patch(
                "src.reporter.handler.Settings.environment", return_value=SETTINGS), patch(
                "src.shared.runtime.Settings.session", return_value=session), patch(
                "src.reporter.handler.Store", return_value=store), patch(
                "src.reporter.handler.send_once") as sender:
            result = report_handler(RUN.event(), None)
        self.assertEqual(result["delivery"], "DISABLED")
        self.assertEqual(result["scan_status"], "COMPLETE")
        sender.assert_not_called()
        session.client.assert_called_once()
        self.assertEqual(session.client.call_args.args[0], "s3")
        self.assertTrue(any(args.args[0] == RUN.prefix + "report.json"
                            for args in store.put_json.call_args_list))

    def test_duplicate_and_uncertain_email(self):
        ddb, ses = Mock(), Mock()
        ses.send_email.return_value = {"MessageId": "synthetic"}
        args = (ddb, ses, "test", RUN.run_id, EMAIL, [EMAIL], "Test", "<p>Test</p>", "Test")
        self.assertEqual(send_once(*args), "SENT")
        ddb.put_item.side_effect = ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        self.assertEqual(send_once(*args), "DUPLICATE_SUPPRESSED")
        ses.send_email.assert_called_once()
        ddb.put_item.side_effect = None
        ses.send_email.side_effect = TimeoutError()
        self.assertEqual(send_once(*args), "AMBIGUOUS")


if __name__ == "__main__":
    unittest.main()
