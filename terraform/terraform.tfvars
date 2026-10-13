aws_region         = "us-east-1"
function_name      = "serverless-task-processor"
queue_name         = "serverless-task-queue"
environment        = "dev"
log_retention_days = 7

# Set to your email to get alarm notifications (AWS sends a confirmation link first).
# Or pass it at apply time:  terraform apply -var="alert_email=you@example.com"
alert_email = ""
