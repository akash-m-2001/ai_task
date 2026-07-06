output "lambda_function_name" {
  description = "Lambda function name"
  value       = aws_lambda_function.task_processor.function_name
}

output "lambda_function_arn" {
  description = "Lambda function ARN"
  value       = aws_lambda_function.task_processor.arn
}

output "sqs_queue_url" {
  description = "SQS queue URL"
  value       = aws_sqs_queue.task_queue.url
}

output "sqs_queue_arn" {
  description = "SQS queue ARN"
  value       = aws_sqs_queue.task_queue.arn
}

output "cloudwatch_log_group" {
  description = "CloudWatch log group name"
  value       = aws_cloudwatch_log_group.lambda_logs.name
}

output "s3_bucket_name" {
  description = "S3 bucket name for file storage"
  value       = aws_s3_bucket.task_storage.id
}

output "dynamodb_table_name" {
  description = "DynamoDB table name for task metadata"
  value       = aws_dynamodb_table.task_metadata.name
}
