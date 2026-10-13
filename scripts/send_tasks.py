"""Send a mix of test tasks to the deployed queue and watch what happens to each.

    python scripts/send_tasks.py            # run from the repo root after `terraform apply`

Reads resource names from `terraform output`, so there is nothing to configure.
Uses your normal AWS CLI credentials.
"""
import json
import subprocess
import time
import uuid
from pathlib import Path

import boto3

TERRAFORM_DIR = Path(__file__).resolve().parent.parent / "terraform"

TASKS = [
    ("uppercase", {"task_type": "uppercase", "data": "hello world"}),
    ("count_words", {"task_type": "count_words", "data": "the quick brown fox"}),
    ("qa (Bedrock)", {"task_type": "qa", "question": "What is cloud computing?",
                      "context": "Cloud computing delivers computing services over the internet on demand."}),
    ("invalid JSON", "{this is not json"),
    ("unknown task type", {"task_type": "teleport", "data": "x"}),
    ("simulate_failure", {"task_type": "simulate_failure", "message": "drill: pretend Bedrock is down"}),
]


def terraform_outputs() -> dict:
    raw = subprocess.run(
        ["terraform", "output", "-json"], cwd=TERRAFORM_DIR, capture_output=True, text=True, check=True
    ).stdout
    return {k: v["value"] for k, v in json.loads(raw).items()}


def main() -> None:
    out = terraform_outputs()
    region = out["sqs_queue_url"].split(".")[1]
    sqs = boto3.client("sqs", region_name=region)
    table = boto3.resource("dynamodb", region_name=region).Table(out["dynamodb_table_name"])

    sent = []
    for label, body in TASKS:
        # Give each structured task its own task_id so we can look it up.
        if isinstance(body, dict):
            body = {**body, "task_id": f"demo-{uuid.uuid4().hex[:8]}"}
        msg = sqs.send_message(QueueUrl=out["sqs_queue_url"], MessageBody=body if isinstance(body, str) else json.dumps(body))
        task_id = body["task_id"] if isinstance(body, dict) else msg["MessageId"]
        sent.append((label, task_id))
        print(f"sent {label:<18} task_id={task_id}")

    print("\nWatching DynamoDB (Ctrl+C to stop). simulate_failure fails 3 times, 3 minutes apart"
          " (the visibility timeout), so it is marked FAILED after ~6 min. SQS moves it to the"
          " dead-letter queue ~3 min later, when it would have been delivered a 4th time: ~9 min in all.\n")
    while True:
        rows = []
        for label, task_id in sent:
            item = table.get_item(Key={"task_id": task_id}).get("Item") or {}
            rows.append((label, item.get("status", "(not yet)"), item.get("attempts", "-"),
                         (item.get("result") or item.get("last_error") or "")[:60]))
        print(time.strftime("%H:%M:%S"))
        for label, status, attempts, detail in rows:
            print(f"  {label:<18} {status:<10} attempts={attempts!s:<3} {detail}")
        dlq = sqs.get_queue_attributes(QueueUrl=out["dead_letter_queue_url"],
                                       AttributeNames=["ApproximateNumberOfMessages"])["Attributes"]
        print(f"  dead-letter queue: {dlq['ApproximateNumberOfMessages']} message(s)\n")
        if all(status in ("SUCCEEDED", "FAILED") for _, status, _, _ in rows) and dlq["ApproximateNumberOfMessages"] != "0":
            print("All tasks settled. Check your email for the dead-letter alarm.")
            break
        time.sleep(15)


if __name__ == "__main__":
    main()
