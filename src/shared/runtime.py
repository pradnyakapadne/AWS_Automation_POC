"""Account guard, run identity, and private S3 evidence access."""
import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

REGION = "ap-south-1"
IST = ZoneInfo("Asia/Kolkata")
SAFE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
SDK_CONFIG = Config(retries={"mode": "standard", "total_max_attempts": 4},
                    connect_timeout=5, read_timeout=25)


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("A timezone-aware timestamp is required")
    return value.astimezone(timezone.utc)


def now():
    return datetime.now(timezone.utc)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      default=lambda v: utc(v).isoformat() if isinstance(v, datetime) else str(v)).encode()


def error_code(exc):
    # Never include SDK exception messages, parameters, or private resource data.
    if isinstance(exc, ClientError):
        return exc.response.get("Error", {}).get("Code", "ClientError")
    return type(exc).__name__


@dataclass(frozen=True)
class Settings:
    account: str
    poc: str
    bucket: str
    alias: str = "standalone-poc"
    region: str = REGION

    def __post_init__(self):
        if not re.fullmatch(r"\d{12}", self.account) or self.account == "000000000000":
            raise ValueError("Explicit AWS account ID required")
        if self.region != REGION or not SAFE_ID.fullmatch(self.poc) or not self.bucket:
            raise ValueError("Invalid POC account configuration")

    @classmethod
    def environment(cls):
        return cls(os.environ["ACCOUNT_ID"], os.environ["POC_ID"],
                   os.environ["BUCKET_NAME"], os.environ.get("ACCOUNT_ALIAS", "standalone-poc"),
                   os.environ.get("POC_REGION", REGION))

    @property
    def policy_prefix(self):
        return f"{self.poc}/policies/"

    @property
    def history_key(self):
        return f"{self.poc}/history/creation.json"

    def session(self):
        session = boto3.Session(region_name=self.region)
        if os.environ.get("AWS_REGION", self.region) != self.region:
            raise ValueError("Unexpected Lambda region")
        if session.client("sts", config=SDK_CONFIG).get_caller_identity()["Account"] != self.account:
            raise PermissionError("Unexpected AWS account")
        return session


@dataclass(frozen=True)
class Run:
    run_id: str
    as_of: datetime
    date: str
    mode: str
    prefix: str

    @classmethod
    def parse(cls, event, settings):
        if event.get("mode") == "scheduled":
            stamp = utc(event["scheduled_time"])
            raw = f"{stamp.isoformat()}|{settings.account}|{settings.region}|custodian"
            run_id = hashlib.sha256(raw.encode()).hexdigest()[:32]
        elif event.get("mode") == "manual":
            stamp = utc(event["as_of"])
            run_id = event["run_id"]
        else:
            raise ValueError("Expected scheduled or manual run")
        if not SAFE_ID.fullmatch(run_id):
            raise ValueError("Invalid run ID")
        date = stamp.astimezone(IST).date().isoformat()
        return cls(run_id, stamp, date, event["mode"],
                   f"{settings.poc}/custodian/{date}/{run_id}/")

    def event(self):
        if self.mode == "scheduled":
            return {"mode": self.mode, "scheduled_time": self.as_of.isoformat()}
        return {"mode": self.mode, "as_of": self.as_of.isoformat(), "run_id": self.run_id}


class Store:
    def __init__(self, s3, settings):
        self.s3, self.settings = s3, settings

    def read(self, key, version=None, optional=False):
        args = {"Bucket": self.settings.bucket, "Key": key,
                "ExpectedBucketOwner": self.settings.account}
        if version is not None:
            args["VersionId"] = version
        try:
            response = self.s3.get_object(**args)
        except ClientError as exc:
            if optional and error_code(exc) in {"NoSuchKey", "NotFound", "404"}:
                return None, None
            raise
        with response["Body"] as stream:
            data = stream.read(16 * 1024 * 1024 + 1)
        if len(data) > 16 * 1024 * 1024:
            raise ValueError("S3 object exceeds POC size limit")
        return data, response.get("VersionId")

    def get_json(self, key, version=None, optional=False):
        data, version_id = self.read(key, version, optional)
        return (json.loads(data) if data is not None else None), version_id

    def put(self, key, data, content_type="application/json", immutable=False):
        args = {"Bucket": self.settings.bucket, "Key": key, "Body": data,
                "ExpectedBucketOwner": self.settings.account, "ContentType": content_type}
        if immutable:
            args["IfNoneMatch"] = "*"
        response = self.s3.put_object(**args)
        return response.get("VersionId")

    def put_json(self, key, data, immutable=False):
        return self.put(key, json_bytes(data), immutable=immutable)
