"""Serialize scanner invocations using the existing DynamoDB delivery table."""
import logging
import time
import uuid

from botocore.exceptions import ClientError

from src.shared.runtime import error_code


# A colon is forbidden in normal run IDs, so this item cannot collide with
# a reporter's delivery record.
LOCK_KEY = "lock:scanner"
# Must outlast the scanner's 210-second Lambda timeout, including clock skew.
LEASE_SECONDS = 300
log = logging.getLogger(__name__)


def acquire(ddb, table, run_id):
    timestamp = int(time.time())
    token = uuid.uuid4().hex
    try:
        ddb.put_item(
            TableName=table,
            Item={
                "run_id": {"S": LOCK_KEY},
                "holder": {"S": run_id},
                "token": {"S": token},
                "expires_at": {"N": str(timestamp + LEASE_SECONDS)},
            },
            ConditionExpression="attribute_not_exists(run_id) OR expires_at < :now",
            ExpressionAttributeValues={":now": {"N": str(timestamp)}},
        )
    except ClientError as exc:
        if error_code(exc) == "ConditionalCheckFailedException":
            return None
        raise
    return token


def release(ddb, table, token):
    try:
        ddb.update_item(
            TableName=table,
            Key={"run_id": {"S": LOCK_KEY}},
            UpdateExpression="SET expires_at=:expired",
            ConditionExpression="#token=:token",
            ExpressionAttributeNames={"#token": "token"},
            ExpressionAttributeValues={
                ":expired": {"N": str(int(time.time()) - 1)},
                ":token": {"S": token},
            },
        )
    except Exception as exc:
        # Never clear an item owned by another invocation. If release fails,
        # the bounded lease expires and DynamoDB can remove the record later.
        log.warning("scanner lease release status=%s", error_code(exc))
