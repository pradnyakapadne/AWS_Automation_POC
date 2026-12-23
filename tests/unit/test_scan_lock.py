"""Offline checks for the scanner's bounded DynamoDB lease."""
import os
import unittest
from unittest.mock import Mock, patch

from botocore.exceptions import ClientError

from src.scanner.handler import handler
from src.scanner.lock import LOCK_KEY, LEASE_SECONDS, acquire, release
from tests.unit.test_core import SETTINGS, RUN


class ScannerLeaseTests(unittest.TestCase):
    def test_lock_acquisition_and_conditional_release(self):
        ddb = Mock()
        with patch("src.scanner.lock.time.time", return_value=1000), patch(
                "src.scanner.lock.uuid.uuid4", return_value=Mock(hex="unique-token")):
            token = acquire(ddb, "existing-table", RUN.run_id)
            self.assertEqual(token, "unique-token")
            item = ddb.put_item.call_args.kwargs["Item"]
            self.assertEqual(item["run_id"]["S"], LOCK_KEY)
            self.assertEqual(int(item["expires_at"]["N"]), 1000 + LEASE_SECONDS)
            self.assertGreater(LEASE_SECONDS, 210)
            self.assertIn("attribute_not_exists", ddb.put_item.call_args.kwargs["ConditionExpression"])
            release(ddb, "existing-table", token)
        update = ddb.update_item.call_args.kwargs
        self.assertEqual(update["ConditionExpression"], "#token=:token")
        self.assertEqual(update["ExpressionAttributeValues"][":token"]["S"], token)
        self.assertEqual(update["ExpressionAttributeValues"][":expired"]["N"], "999")

    def test_busy_scanner_skips_without_touching_evidence(self):
        session, ddb, store = Mock(), Mock(), Mock()
        session.client.side_effect = lambda name, **_: ddb if name == "dynamodb" else Mock()
        ddb.put_item.side_effect = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        with patch.dict(os.environ, {"SCAN_LOCK_TABLE": "existing-table"}), patch(
                "src.scanner.handler.Settings.environment", return_value=SETTINGS), patch(
                "src.shared.runtime.Settings.session", return_value=session), patch(
                "src.scanner.handler.Store", return_value=store), patch(
                "src.scanner.handler.run_locked") as scan:
            response = handler(RUN.event(), None)
        self.assertEqual(response["scan_lock_status"], "BUSY")
        scan.assert_not_called()
        store.get_json.assert_not_called()
        ddb.update_item.assert_not_called()

    def test_release_even_after_scan_raises(self):
        session, ddb = Mock(), Mock()
        session.client.side_effect = lambda name, **_: ddb if name == "dynamodb" else Mock()
        with patch.dict(os.environ, {"SCAN_LOCK_TABLE": "existing-table"}), patch(
                "src.scanner.handler.Settings.environment", return_value=SETTINGS), patch(
                "src.shared.runtime.Settings.session", return_value=session), patch(
                "src.scanner.handler.Store", return_value=Mock()), patch(
                "src.scanner.handler.run_locked", side_effect=RuntimeError("synthetic scan failure")):
            with self.assertRaises(RuntimeError):
                handler(RUN.event(), None)
        ddb.update_item.assert_called_once()
