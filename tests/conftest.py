import io
import json
import os
import sys

import boto3
import pytest
from moto import mock_aws

# Make src/ importable the way Lambda sees it (flat modules).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.update(
    AWS_DEFAULT_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="testing",  # moto fake credentials; never reach AWS
    AWS_SECRET_ACCESS_KEY="testing",
    DYNAMODB_TABLE_NAME="test-tasks",
    S3_BUCKET_NAME="test-bucket",
    MAX_RECEIVE_COUNT="3",
)

import lambda_handler  # noqa: E402
import storage  # noqa: E402
import task_processor  # noqa: E402


@pytest.fixture(autouse=True)
def aws():
    """Fresh in-memory DynamoDB table and S3 bucket for every test."""
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="test-tasks",
            KeySchema=[{"AttributeName": "task_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "task_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        boto3.client("s3").create_bucket(Bucket="test-bucket")
        storage._table.cache_clear()
        storage._s3.cache_clear()
        yield
        storage._table.cache_clear()
        storage._s3.cache_clear()


class FakeBedrock:
    """Stands in for the bedrock-runtime client."""

    def __init__(self, answer="Machine learning learns from data.", error=None):
        self.answer = answer
        self.error = error
        self.calls = 0

    def invoke_model(self, modelId, body):
        self.calls += 1
        if self.error:
            raise self.error
        payload = {"output": {"message": {"content": [{"text": f"  {self.answer}  "}]}}}
        return {"body": io.BytesIO(json.dumps(payload).encode())}


@pytest.fixture
def bedrock(monkeypatch):
    fake = FakeBedrock()
    monkeypatch.setattr(task_processor, "bedrock_client", lambda: fake)
    return fake


def sqs_record(body, message_id="msg-1", receive_count=1):
    return {
        "messageId": message_id,
        "body": body if isinstance(body, str) else json.dumps(body),
        "attributes": {"ApproximateReceiveCount": str(receive_count)},
    }


def run(*records):
    return lambda_handler.lambda_handler({"Records": list(records)}, None)


def task_record(task_id):
    return boto3.resource("dynamodb").Table("test-tasks").get_item(Key={"task_id": task_id}).get("Item")


def s3_result(task_id):
    obj = boto3.client("s3").get_object(Bucket="test-bucket", Key=f"results/{task_id}.json")
    return json.loads(obj["Body"].read())
