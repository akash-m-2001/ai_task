"""DynamoDB task records (status + metadata) and S3 result artifacts.

One DynamoDB item per task, keyed by task_id:
    status        RUNNING | SUCCEEDED | RETRYING | FAILED
    attempts      SQS ApproximateReceiveCount when last processed
    result        small results inline (<= INLINE_RESULT_LIMIT chars)
    result_s3_key always set on success: s3://<bucket>/results/<task_id>.json
    last_error, task_type, created_at, updated_at, expiration_time (TTL)
"""
import json
import os
import time
from datetime import datetime, timezone
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

INLINE_RESULT_LIMIT = 1000
RECORD_TTL_DAYS = int(os.getenv("RECORD_TTL_DAYS", "30"))


class AlreadySucceeded(Exception):
    """A duplicate delivery of a task that already finished."""


@lru_cache(maxsize=1)
def _table():
    return boto3.resource("dynamodb").Table(os.environ["DYNAMODB_TABLE_NAME"])


@lru_cache(maxsize=1)
def _s3():
    return boto3.client("s3")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _expiration() -> int:
    return int(time.time()) + RECORD_TTL_DAYS * 86400


def start_attempt(task_id: str, task_type: str | None, attempt: int) -> None:
    """Mark the task RUNNING. Atomic guard against duplicate deliveries: if the
    task already SUCCEEDED, raise AlreadySucceeded instead of running it again."""
    try:
        _table().update_item(
            Key={"task_id": task_id},
            UpdateExpression=(
                "SET #status = :running, attempts = :attempt, task_type = :type, "
                "updated_at = :now, created_at = if_not_exists(created_at, :now), expiration_time = :exp"
            ),
            ConditionExpression="attribute_not_exists(#status) OR #status <> :succeeded",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":running": "RUNNING",
                ":succeeded": "SUCCEEDED",
                ":attempt": attempt,
                ":type": task_type or "unknown",
                ":now": _now(),
                ":exp": _expiration(),
            },
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise AlreadySucceeded(task_id) from e
        raise


def record_success(task_id: str, task: dict, result, attempt: int) -> str:
    """Write the full result to S3, then mark the task SUCCEEDED in DynamoDB."""
    key = f"results/{task_id}.json"
    _s3().put_object(
        Bucket=os.environ["S3_BUCKET_NAME"],
        Key=key,
        Body=json.dumps(
            {"task_id": task_id, "task": task, "result": result, "attempt": attempt, "completed_at": _now()},
            indent=2,
        ).encode(),
        ContentType="application/json",
    )
    inline = json.dumps(result)
    _table().update_item(
        Key={"task_id": task_id},
        UpdateExpression=(
            "SET #status = :ok, result_s3_key = :key, updated_at = :now, expiration_time = :exp"
            + (", #result = :result" if len(inline) <= INLINE_RESULT_LIMIT else "")
            + " REMOVE last_error"
        ),
        ExpressionAttributeNames={"#status": "status", **({"#result": "result"} if len(inline) <= INLINE_RESULT_LIMIT else {})},
        ExpressionAttributeValues={
            ":ok": "SUCCEEDED",
            ":key": key,
            ":now": _now(),
            ":exp": _expiration(),
            **({":result": inline} if len(inline) <= INLINE_RESULT_LIMIT else {}),
        },
    )
    return key


def record_failure(task_id: str, task_type: str | None, attempt: int, error: str, final: bool) -> None:
    """FAILED if no more attempts will happen, otherwise RETRYING."""
    _table().update_item(
        Key={"task_id": task_id},
        UpdateExpression=(
            "SET #status = :status, attempts = :attempt, task_type = if_not_exists(task_type, :type), "
            "last_error = :error, updated_at = :now, created_at = if_not_exists(created_at, :now), "
            "expiration_time = :exp"
        ),
        ExpressionAttributeNames={"#status": "status"},
        ExpressionAttributeValues={
            ":status": "FAILED" if final else "RETRYING",
            ":attempt": attempt,
            ":type": task_type or "unknown",
            ":error": error[:2000],
            ":now": _now(),
            ":exp": _expiration(),
        },
    )
