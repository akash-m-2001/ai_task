# Serverless AI Task Processing System

[![ci](https://github.com/akash-m-2001/serverless_ai_task_processing_system/actions/workflows/ci.yml/badge.svg)](https://github.com/akash-m-2001/serverless_ai_task_processing_system/actions/workflows/ci.yml)

An event-driven task processor on AWS. Producers drop JSON tasks on an SQS queue; a Python Lambda processes them in batches, calls Amazon Bedrock (Nova Lite) for AI question answering, records every task's status in DynamoDB and its result in S3. Failures are retried individually and end up in a dead-letter queue that emails you through SNS. All of it is defined in Terraform.

**Stack:** AWS Lambda (Python 3.12) · SQS + dead-letter queue · DynamoDB · S3 · Bedrock · SNS · CloudWatch (logs, alarms, dashboard) · IAM · Terraform · pytest + moto (23 tests, 98% coverage) · GitHub Actions

## Architecture

```
                         ┌──────────────── retry (only the failed messages) ───────────────┐
                         ▼                                                                  │
 producer ──► SQS task queue ──► Lambda (batch of ≤10) ──► returns {"batchItemFailures"} ───┘
                  │                  │
                  │ after 3 failed   ├──► DynamoDB  task record: status, attempts, error, TTL
                  │ deliveries       ├──► S3        results/<task_id>.json
                  ▼                  └──► Bedrock   Nova Lite, for "qa" tasks
          dead-letter queue
                  │
                  ▼
     CloudWatch alarm ──► SNS topic ──► email
     (also: Lambda errors, queue backlog > 10 min)
```

## How failures are handled

Every message ends in exactly one place: done, recorded as failed, or in the dead-letter queue. Nothing is silently dropped.

| What went wrong | Example | What happens |
|---|---|---|
| Nothing | | DynamoDB `SUCCEEDED`, result in S3 (and inline in DynamoDB if small) |
| **Bad input**: retrying can't help | invalid JSON, unknown `task_type`, missing field | DynamoDB `FAILED` with the reason; message deleted, not retried |
| **Transient**: retrying might help | Bedrock throttling or outage, S3/DynamoDB hiccup | DynamoDB `RETRYING`; only this message is returned in `batchItemFailures`, so SQS redelivers it after the visibility timeout |
| Transient, 3rd attempt | | DynamoDB `FAILED`; SQS moves the message to the **dead-letter queue** (kept 14 days); the alarm emails you |
| Duplicate delivery | SQS is at-least-once | A conditional DynamoDB write sees the task already `SUCCEEDED` and skips it, so Bedrock isn't called (or billed) twice |

Producers can include their own `task_id` so that *re-sending* the same task (which creates a new SQS message) is also deduplicated.

## Design decisions

- **Partial batch responses** (`ReportBatchItemFailures`): without them, one failure in a batch of 10 means either retrying all 10 or losing the failure. With them, only the failures come back.
- **Visibility timeout = 6 × Lambda timeout** (180s vs 30s), per AWS guidance, so a message isn't redelivered while an invocation (including Lambda's own retries) may still be working on it.
- **DynamoDB as the task ledger:** one item per task, `PAY_PER_REQUEST`, TTL-expired after 30 days. S3 holds full results (lifecycle-expired after 30 days); DynamoDB inlines results up to 1 KB.
- **Least-privilege IAM:** each permission is scoped to one resource: `PutObject` only under `results/`, `UpdateItem`/`GetItem` on one table, `InvokeModel` on the one Nova Lite model ARN, logs on the one log group.
- **Alerting via SNS:** three alarms: anything in the DLQ, unhandled Lambda errors, and the oldest queued message waiting over 10 minutes. The DLQ alarm counts visible *and* in-flight messages, so inspecting a dead-lettered task doesn't trigger a false "OK".

## Deploy

Requires an AWS account, the AWS CLI (`aws configure`), and Terraform ≥ 1.5. For `qa` tasks, the Nova Lite model must be available to your account in Bedrock (check *Bedrock → Model access* in the console).

```bash
cd terraform
terraform init
terraform apply -var="alert_email=you@example.com"
```

AWS sends a **subscription confirmation email**; click the link, or alarms can't email you.

Deployment takes about 1–2 minutes. `terraform output` prints the queue URLs, table, bucket and dashboard link.

## Try it

```bash
pip install boto3
python scripts/send_tasks.py
```

The script sends six tasks (two text tasks, one Bedrock `qa`, invalid JSON, an unknown task type, and `simulate_failure`), then prints each task's DynamoDB status every 15 seconds. Expect:

- text and `qa` tasks → `SUCCEEDED` within seconds
- invalid JSON and unknown type → `FAILED`, never retried
- `simulate_failure` → `RETRYING` (attempts 1, 2), then `FAILED` with attempts 3 after about 6 minutes. About 3 minutes later, when SQS would deliver it a 4th time, it moves it to the dead-letter queue instead (~9 minutes in all). The alarm email follows within a few minutes.

Or send one yourself:

```bash
aws sqs send-message --queue-url "$(terraform -chdir=terraform output -raw sqs_queue_url)" \
  --message-body '{"task_type": "qa", "question": "What is SQS?", "context": "SQS is a managed message queue."}'
```

## Test

```bash
pip install -r requirements-dev.txt
pytest
```

The tests run the real handler against in-memory DynamoDB and S3 ([moto](https://github.com/getmoto/moto)) and a fake Bedrock client, so they need no AWS account and cost nothing. They cover every row of the failure table above, mixed batches, duplicate deliveries, and outages of S3, DynamoDB and Bedrock. CI also runs `terraform fmt -check` and `terraform validate`.

## Tear down

```bash
cd terraform
terraform destroy
```

## Cost

At hobby volume this stays at or near the AWS free tier: Lambda, SQS, SNS email and DynamoDB on-demand are pennies per thousand tasks. Bedrock Nova Lite is billed per token, so a short `qa` task is a fraction of a cent. Run `terraform destroy` when you're done experimenting.

## Project structure

```
src/
  lambda_handler.py   SQS entry point: per-message handling, partial batch failures
  task_processor.py   task logic (text ops, Bedrock qa); InvalidTask vs transient errors
  storage.py          DynamoDB task records, S3 result files, duplicate-delivery guard
terraform/            all AWS resources
scripts/send_tasks.py end-to-end demo against a deployed stack
tests/                pytest + moto
```

The PDF in the repo documents the first version of this project, before the failure handling, storage and alerting described above.

## Author

Akash Muthukumar · [github.com/akash-m-2001](https://github.com/akash-m-2001)
