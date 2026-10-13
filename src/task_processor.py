"""Core task logic. Pure functions plus one Bedrock call.

Errors are split by whether retrying can help:
  * InvalidTask   - the message itself is bad (unknown type, missing field).
                    Retrying will fail the same way, so the caller records it
                    as FAILED and does not retry.
  * anything else - e.g. Bedrock throttling or an outage. Transient, so the
                    caller reports it to SQS for redelivery (and, after the
                    max receive count, the dead-letter queue).
"""
import json
import logging
import os
from functools import lru_cache

import boto3

logger = logging.getLogger(__name__)

BEDROCK_MODEL_ID = os.getenv("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")

TEXT_TASKS = {
    "uppercase": lambda text: text.upper(),
    "reverse": lambda text: text[::-1],
    "length": len,
    "count_words": lambda text: len(text.split()),
}


class InvalidTask(ValueError):
    """The task can never succeed as written; do not retry it."""


@lru_cache(maxsize=1)
def bedrock_client():
    # Created once per Lambda execution environment and reused while warm.
    return boto3.client("bedrock-runtime")


def process_task(task: dict):
    if not isinstance(task, dict):
        raise InvalidTask("task must be a JSON object")
    task_type = task.get("task_type")
    if task_type is None:
        raise InvalidTask("missing field: task_type")

    if task_type in TEXT_TASKS:
        return TEXT_TASKS[task_type](_require_text(task, "data"))
    if task_type == "qa":
        return answer_question(_require_text(task, "question"), _require_text(task, "context"))
    if task_type == "simulate_failure":
        # Behaves like an outage: retried, then dead-lettered. For demos and drills.
        raise RuntimeError(task.get("message", "simulated transient failure"))
    raise InvalidTask(f"unknown task_type: {task_type!r}")


def _require_text(task: dict, field: str) -> str:
    value = task.get(field)
    if not isinstance(value, str):
        raise InvalidTask(f"missing or non-string field: {field}")
    return value


def answer_question(question: str, context: str) -> str:
    """Ask Amazon Nova Lite on Bedrock. Bedrock errors propagate (transient)."""
    prompt = f"Answer the following question based on the provided context.\n\nContext: {context}\n\nQuestion: {question}"
    response = bedrock_client().invoke_model(
        modelId=BEDROCK_MODEL_ID,
        body=json.dumps({"messages": [{"role": "user", "content": [{"text": prompt}]}]}),
    )
    result = json.loads(response["body"].read())
    try:
        return result["output"]["message"]["content"][0]["text"].strip()
    except (KeyError, IndexError, TypeError):
        logger.error("unexpected Bedrock response shape: %s", json.dumps(result)[:500])
        raise RuntimeError("unexpected Bedrock response shape")
