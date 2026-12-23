"""One SES sending attempt per scan ID, with durable tracking."""
import time
from botocore.exceptions import ClientError
from src.shared.runtime import error_code


def send_once(ddb, ses, table, run_id, sender, recipients, subject, html, text):
    if not recipients or len(recipients) > 50 or len(set(recipients)) != len(recipients):
        raise ValueError("Approved unique SES recipients required")
    try:
        ddb.put_item(TableName=table, Item={"run_id": {"S": run_id}, "status": {"S": "SENDING"},
                     "started_at": {"N": str(int(time.time()))}}, ConditionExpression="attribute_not_exists(run_id)")
    except ClientError as exc:
        if error_code(exc) == "ConditionalCheckFailedException":
            return "DUPLICATE_SUPPRESSED"
        raise
    key = {"run_id": {"S": run_id}}
    expiry = {"N": str(int(time.time()) + 30 * 86400)}
    # SES client must use total_max_attempts=1. Never retry a possibly
    # delivered message on failure, including SDK timeout.
    try:
        response = ses.send_email(Source=sender, Destination={"ToAddresses": recipients},
                                  Message={"Subject": {"Data": subject, "Charset": "UTF-8"},
                                           "Body": {"Html": {"Data": html, "Charset": "UTF-8"},
                                                    "Text": {"Data": text, "Charset": "UTF-8"}}})
    except Exception:
        ddb.update_item(TableName=table, Key=key,
                        UpdateExpression="SET #status=:status, expires_at=:ttl",
                        ExpressionAttributeNames={"#status": "status"},
                        ExpressionAttributeValues={":status": {"S": "AMBIGUOUS"}, ":ttl": expiry})
        return "AMBIGUOUS"
    ddb.update_item(TableName=table, Key=key, UpdateExpression="SET #status=:status, message_id=:message, expires_at=:ttl",
                    ExpressionAttributeNames={"#status": "status"},
                    ExpressionAttributeValues={":status": {"S": "SENT"}, ":message": {"S": response["MessageId"]},
                                               ":ttl": expiry})
    return "SENT"
