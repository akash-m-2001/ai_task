import pytest
from botocore.exceptions import ClientError

from conftest import run, s3_result, sqs_record, task_record
import storage
import task_processor


@pytest.mark.parametrize(
    "task_type, data, expected",
    [("uppercase", "hello world", "HELLO WORLD"), ("reverse", "abc", "cba"), ("length", "hello", 5), ("count_words", "a b c", 3)],
)
def test_text_task_succeeds_and_is_stored(task_type, data, expected):
    response = run(sqs_record({"task_type": task_type, "data": data}))

    assert response == {"batchItemFailures": []}
    item = task_record("msg-1")
    assert item["status"] == "SUCCEEDED"
    assert item["attempts"] == 1
    assert item["result"] == __import__("json").dumps(expected)
    assert item["result_s3_key"] == "results/msg-1.json"
    assert "last_error" not in item
    assert s3_result("msg-1")["result"] == expected


def test_qa_task_calls_bedrock_and_stores_answer(bedrock):
    run(sqs_record({"task_type": "qa", "question": "What is ML?", "context": "ML is..."}))

    assert bedrock.calls == 1
    assert task_record("msg-1")["status"] == "SUCCEEDED"
    assert s3_result("msg-1")["result"] == "Machine learning learns from data."


def test_large_results_live_only_in_s3():
    run(sqs_record({"task_type": "uppercase", "data": "x" * 5000}))

    item = task_record("msg-1")
    assert item["status"] == "SUCCEEDED"
    assert "result" not in item  # too big to inline
    assert s3_result("msg-1")["result"] == "X" * 5000


@pytest.mark.parametrize(
    "body, error",
    [
        ("{not json", "invalid JSON"),
        ({"task_type": "teleport", "data": "x"}, "unknown task_type"),
        ({"task_type": "uppercase"}, "missing or non-string field: data"),
        ({"data": "x"}, "missing field: task_type"),
        ({"task_type": "qa", "question": "q"}, "missing or non-string field: context"),
        (["not", "an", "object"], "task must be a JSON object"),
    ],
)
def test_bad_input_is_recorded_as_failed_and_not_retried(body, error):
    response = run(sqs_record(body))

    assert response == {"batchItemFailures": []}  # retrying can't fix bad input
    item = task_record("msg-1")
    assert item["status"] == "FAILED"
    assert error in item["last_error"]


def test_transient_failure_is_retried(bedrock):
    bedrock.error = ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "InvokeModel")

    response = run(sqs_record({"task_type": "qa", "question": "q", "context": "c"}))

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    item = task_record("msg-1")
    assert item["status"] == "RETRYING"
    assert item["attempts"] == 1
    assert "ThrottlingException" in item["last_error"]


def test_retry_that_succeeds_clears_the_error(bedrock):
    task = {"task_type": "qa", "question": "q", "context": "c"}
    bedrock.error = RuntimeError("Bedrock outage")
    run(sqs_record(task, receive_count=1))

    bedrock.error = None
    response = run(sqs_record(task, receive_count=2))  # SQS redelivers it

    assert response == {"batchItemFailures": []}
    item = task_record("msg-1")
    assert item["status"] == "SUCCEEDED"
    assert item["attempts"] == 2
    assert "last_error" not in item


def test_last_attempt_is_marked_failed_and_sent_to_dlq(bedrock):
    bedrock.error = RuntimeError("Bedrock outage")

    response = run(sqs_record({"task_type": "qa", "question": "q", "context": "c"}, receive_count=3))

    # Still reported as failed, so SQS moves it to the dead-letter queue.
    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    item = task_record("msg-1")
    assert item["status"] == "FAILED"
    assert item["attempts"] == 3


def test_only_failed_messages_in_a_batch_are_retried(bedrock):
    bedrock.error = RuntimeError("Bedrock outage")

    response = run(
        sqs_record({"task_type": "uppercase", "data": "ok"}, message_id="good"),
        sqs_record({"task_type": "qa", "question": "q", "context": "c"}, message_id="flaky"),
        sqs_record("{broken", message_id="bad"),
    )

    assert response == {"batchItemFailures": [{"itemIdentifier": "flaky"}]}
    assert task_record("good")["status"] == "SUCCEEDED"
    assert task_record("flaky")["status"] == "RETRYING"
    assert task_record("bad")["status"] == "FAILED"


def test_duplicate_delivery_of_a_finished_task_is_skipped(bedrock):
    task = {"task_type": "qa", "question": "q", "context": "c"}
    run(sqs_record(task))
    first = task_record("msg-1")

    response = run(sqs_record(task, receive_count=2))  # SQS at-least-once delivery

    assert response == {"batchItemFailures": []}
    assert bedrock.calls == 1  # the model was not called (or billed) twice
    assert task_record("msg-1") == first


def test_producer_supplied_task_id_deduplicates_resends(bedrock):
    task = {"task_id": "order-42", "task_type": "qa", "question": "q", "context": "c"}
    run(sqs_record(task, message_id="first-send"))
    run(sqs_record(task, message_id="second-send"))  # new SQS message, same task

    assert bedrock.calls == 1
    assert task_record("order-42")["status"] == "SUCCEEDED"
    assert task_record("first-send") is None


def test_storage_outage_is_retried(monkeypatch):
    def s3_down(*args, **kwargs):
        raise ClientError({"Error": {"Code": "ServiceUnavailable", "Message": "S3 down"}}, "PutObject")

    monkeypatch.setattr(storage, "record_success", s3_down)
    response = run(sqs_record({"task_type": "uppercase", "data": "hi"}))

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    assert task_record("msg-1")["status"] == "RETRYING"


def test_retry_still_happens_if_dynamodb_is_down(monkeypatch, bedrock):
    """Even if we can't record the failure, the message must still be retried."""
    bedrock.error = RuntimeError("Bedrock outage")
    monkeypatch.setattr(storage, "record_failure", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("DynamoDB down")))

    response = run(sqs_record({"task_type": "qa", "question": "q", "context": "c"}))

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}


def test_unexpected_bedrock_response_is_retried(monkeypatch):
    class OddBedrock:
        def invoke_model(self, **kwargs):
            import io

            return {"body": io.BytesIO(b'{"unexpected": true}')}

    monkeypatch.setattr(task_processor, "bedrock_client", lambda: OddBedrock())
    response = run(sqs_record({"task_type": "qa", "question": "q", "context": "c"}))

    assert response == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    assert "unexpected Bedrock response shape" in task_record("msg-1")["last_error"]


def test_empty_event():
    assert run() == {"batchItemFailures": []}


def test_simulated_failure_retries_then_dead_letters():
    task = {"task_type": "simulate_failure", "message": "drill"}

    first = run(sqs_record(task, receive_count=1))
    last = run(sqs_record(task, receive_count=3))

    assert first == last == {"batchItemFailures": [{"itemIdentifier": "msg-1"}]}
    item = task_record("msg-1")
    assert item["status"] == "FAILED"
    assert item["last_error"] == "RuntimeError: drill"
