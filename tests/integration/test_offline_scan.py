"""Run real Custodian inventory policies with botocore Stubber, entirely offline."""
import tempfile
import unittest
from unittest.mock import Mock, patch

import boto3
from botocore.stub import Stubber
from c7n.utils import reset_session_cache

from src.scanner.inventory import scan
from src.scanner.tagging import apply_owner
from tests.unit.test_core import FakeStore, SETTINGS, RUN, EMAIL, policies


class InventoryIntegration(unittest.TestCase):
    def test_account_scope_owner_tagging(self):
        session = boto3.Session(aws_access_key_id="synthetic", aws_secret_access_key="synthetic",
                                region_name=SETTINGS.region)
        client = session.client("ec2")
        fake_session = Mock()
        fake_session.client.return_value = client
        for owner in (None, ""):
            with self.subTest(owner=owner), Stubber(client) as stub:
                row = {"resource_type": "EBS", "resource_id": "vol-001", "owner": owner,
                       "owner_status": "missing", "poc_id": None, "proposed_owner": EMAIL,
                       "findings": ["missing-owner"]}
                fresh = {"VolumeId": "vol-001", "State": "available",
                         "Tags": [] if owner is None else [{"Key": "owner", "Value": owner}]}
                tagged = dict(fresh, Tags=[{"Key": "owner", "Value": EMAIL}])
                stub.add_response("create_tags", {}, {"DryRun": False, "Resources": ["vol-001"],
                                                      "Tags": [{"Key": "owner", "Value": EMAIL}]})
                try:
                    with tempfile.TemporaryDirectory() as temp, patch(
                            "src.scanner.inventory.SessionFactory", return_value=lambda: fake_session), patch(
                            "src.scanner.tagging.describe", side_effect=[fresh, tagged]):
                        apply_owner(row, client, SETTINGS, temp, True, {EMAIL}, scope="account")
                    self.assertEqual(row["tag_action"], "applied")
                    self.assertEqual(row["owner"], EMAIL)
                    stub.assert_no_pending_responses()
                finally:
                    reset_session_cache()

    def test_account_scope_skips_nonempty_owner(self):
        row = {"resource_type": "EBS", "resource_id": "vol-001", "owner": "  ",
               "poc_id": None, "proposed_owner": EMAIL}
        with tempfile.TemporaryDirectory() as temp, patch("src.scanner.tagging.describe") as describe:
            apply_owner(row, Mock(), SETTINGS, temp, True, {EMAIL}, scope="account")
        self.assertEqual(row["tag_reason"], "owner-value-not-empty")
        describe.assert_not_called()

    def test_scoped_custodian_tag_action(self):
        session = boto3.Session(aws_access_key_id="synthetic", aws_secret_access_key="synthetic",
                               region_name=SETTINGS.region)
        client = session.client("ec2")
        fake_session = Mock()
        fake_session.client.return_value = client
        resources = [
            ("EC2", "i-001", {"InstanceId": "i-001", "State": {"Name": "running"}}),
            ("EBS", "vol-001", {"VolumeId": "vol-001", "State": "in-use"}),
            ("EIP", "eipalloc-001", {"AllocationId": "eipalloc-001", "AssociationId": "eipassoc-001"}),
        ]
        for kind, resource_id, metadata in resources:
            with self.subTest(kind=kind), Stubber(client) as stub:
                row = {"resource_type": kind, "resource_id": resource_id, "owner": None,
                       "owner_status": "missing", "poc_id": SETTINGS.poc, "proposed_owner": EMAIL,
                       "findings": ["missing-owner"]}
                fresh = dict(metadata, Tags=[{"Key": "poc_id", "Value": SETTINGS.poc}])
                tagged = dict(fresh, Tags=fresh["Tags"] + [{"Key": "owner", "Value": EMAIL}])
                stub.add_response("create_tags", {}, {"DryRun": False, "Resources": [resource_id],
                                                      "Tags": [{"Key": "owner", "Value": EMAIL}]})
                try:
                    with tempfile.TemporaryDirectory() as temp, patch(
                            "src.scanner.inventory.SessionFactory", return_value=lambda: fake_session), patch(
                            "src.scanner.tagging.describe", side_effect=[fresh, tagged]):
                        from src.shared.policies import validate_files
                        validate_files(policies())
                        apply_owner(row, client, SETTINGS, temp, True, {EMAIL})
                    self.assertEqual(row["tag_action"], "applied")
                    self.assertEqual(row["owner_status_before"], "missing")
                    self.assertEqual(row["owner"], EMAIL)
                    self.assertEqual(row["findings"], ["missing-owner"])
                    stub.assert_no_pending_responses()
                finally:
                    reset_session_cache()

    def test_real_custodian_inventory_and_candidates(self):
        session = boto3.Session(aws_access_key_id="synthetic", aws_secret_access_key="synthetic",
                               region_name=SETTINGS.region)
        client = session.client("ec2")
        stub = Stubber(client)
        stub.add_response("describe_instances", {
            "Reservations": [{"Instances": [{"InstanceId": "i-001", "State": {"Name": "running", "Code": 16},
                                             "Tags": [{"Key": "Name", "Value": "offline"}]}]}]}, {})
        stub.add_response("describe_volumes", {"Volumes": [{"VolumeId": "vol-001", "State": "available",
                                                            "Attachments": []}]})
        stub.add_response("describe_addresses", {"Addresses": [{"AllocationId": "eipalloc-001",
                                                               "PublicIp": "192.0.2.1"}]}, {})
        fake_session = Mock()
        fake_session.client.return_value = client
        stub.activate()
        try:
            with tempfile.TemporaryDirectory() as temp, patch(
                    "src.scanner.inventory.SessionFactory", return_value=lambda: fake_session):
                raw, matches, sources, errors = scan(policies(), SETTINGS, temp, FakeStore(), RUN)
            self.assertFalse(errors)
            self.assertEqual({key: len(value) for key, value in raw.items()}, {"EC2": 1, "EBS": 1, "EIP": 1})
            self.assertIn("ec2-running", matches[("EC2", "i-001")])
            self.assertIn("ebs-unattached", matches[("EBS", "vol-001")])
            self.assertIn("eip-unassociated", matches[("EIP", "eipalloc-001")])
            stub.assert_no_pending_responses()
        finally:
            stub.deactivate()
            reset_session_cache()

    def test_denied_inventory_is_partial_not_zero(self):
        session = boto3.Session(aws_access_key_id="synthetic", aws_secret_access_key="synthetic",
                               region_name=SETTINGS.region)
        client = session.client("ec2")
        with Stubber(client) as stub:
            stub.add_client_error("describe_instances", service_error_code="UnauthorizedOperation",
                                  http_status_code=403, expected_params={})
            stub.add_response("describe_volumes", {"Volumes": []})
            stub.add_response("describe_addresses", {"Addresses": []}, {})
            fake_session = Mock()
            fake_session.client.return_value = client
            try:
                with tempfile.TemporaryDirectory() as temp, patch(
                        "src.scanner.inventory.SessionFactory", return_value=lambda: fake_session):
                    _, _, sources, errors = scan(policies(), SETTINGS, temp, FakeStore(), RUN)
                self.assertEqual(sources["EC2"]["status"], "FAILED")
                self.assertIsNone(sources["EC2"]["count"])
                self.assertEqual(sources["EBS"]["count"], 0)
                self.assertEqual(errors[0]["code"], "UnauthorizedOperation")
            finally:
                reset_session_cache()
