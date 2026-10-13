"""SQS-triggered Lambda entry point.

The event source mapping has ReportBatchItemFailures enabled, so the return
value tells SQS exactly which messages failed. Only those become visible again
and are retried; after the queue's maxReceiveCount they move to the
dead-letter queue. Everything else in the batch is deleted as done.
"""
import json
import logging
import os

import storage
from task_processor import InvalidTask, process_task

logger = logging.getLogger()
logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))

MAX_RECEIVE_COUNT = int(os.getenv("MAX_RECEIVE_COUNT", "3"))


def lambda_handler(event, context):
    failures = []
    records = event.get("Records", [])
    for record in records:
        if not handle_record(record):
            failures.append({"itemIdentifier": record["messageId"]})

    logger.info("processed %d message(s), %d to retry", len(records), len(failures))
    return {"batchItemFailures": failures}


def handle_record(record: dict) -> bool:
    """Process one SQS message. Returns False if SQS should redeliver it."""
    message_id = record["messageId"]
    attempt = int(record.get("attributes", {}).get("ApproximateReceiveCount", "1"))

    try:
        task = json.loads(record["body"])
    except json.JSONDecodeError as e:
        storage.record_failure(message_id, None, attempt, f"invalid JSON: {e}", final=True)
        logger.warning("message %s: invalid JSON, not retrying", message_id)
        return True  # retrying can't fix it

    # Producers may supply their own task_id so a resent task is recognised as
    # the same task (SQS assigns a new messageId to every send).
    task_id = str(task.get("task_id") or message_id) if isinstance(task, dict) else message_id
    task_type = task.get("task_type") if isinstance(task, dict) else None

    try:
        storage.start_attempt(task_id, task_type, attempt)
    except storage.AlreadySucceeded:
        logger.info("task %s already succeeded; skipping duplicate delivery", task_id)
        return True

    try:
        result = process_task(task)
    except InvalidTask as e:
        storage.record_failure(task_id, task_type, attempt, f"invalid task: {e}", final=True)
        logger.warning("task %s: invalid task (%s), not retrying", task_id, e)
        return True
    except Exception as e:
        return _transient_failure(task_id, task_type, attempt, e)

    try:
        key = storage.record_success(task_id, task, result, attempt)
    except Exception as e:
        return _transient_failure(task_id, task_type, attempt, e)

    logger.info("task %s succeeded on attempt %d -> s3://%s/%s", task_id, attempt, os.getenv("S3_BUCKET_NAME"), key)
    return True


def _transient_failure(task_id: str, task_type, attempt: int, error: Exception) -> bool:
    final = attempt >= MAX_RECEIVE_COUNT
    logger.error(
        "task %s attempt %d/%d failed: %s%s",
        task_id, attempt, MAX_RECEIVE_COUNT, error, " -> moving to dead-letter queue" if final else "; will retry",
        exc_info=True,
    )
    try:
        storage.record_failure(task_id, task_type, attempt, f"{type(error).__name__}: {error}", final=final)
    except Exception:
        logger.exception("could not record failure for task %s", task_id)
    return False  # let SQS redeliver it (or dead-letter it on the last attempt)
