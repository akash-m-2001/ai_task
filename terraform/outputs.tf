output "lambda_function_name" {
  value = aws_lambda_function.task_processor.function_name
}

output "sqs_queue_url" {
  value = aws_sqs_queue.task_queue.url
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.dead_letter.url
}

output "dynamodb_table_name" {
  value = aws_dynamodb_table.task_metadata.name
}

output "s3_bucket_name" {
  value = aws_s3_bucket.task_storage.id
}

output "sns_alerts_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "cloudwatch_log_group" {
  value = aws_cloudwatch_log_group.lambda_logs.name
}

output "dashboard_url" {
  value = "https://${var.aws_region}.console.aws.amazon.com/cloudwatch/home?region=${var.aws_region}#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}
