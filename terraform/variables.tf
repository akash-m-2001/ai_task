variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "function_name" {
  description = "Lambda function name (also prefixes the other resources)"
  type        = string
  default     = "serverless-task-processor"
}

variable "queue_name" {
  description = "SQS queue name"
  type        = string
  default     = "serverless-task-queue"
}

variable "environment" {
  description = "Environment name, applied as a tag"
  type        = string
  default     = "dev"
}

variable "log_retention_days" {
  description = "CloudWatch log retention in days"
  type        = number
  default     = 7
}

variable "bedrock_model_id" {
  description = "Bedrock model used for qa tasks"
  type        = string
  default     = "amazon.nova-lite-v1:0"
}

variable "max_receive_count" {
  description = "Deliveries per message before it moves to the dead-letter queue"
  type        = number
  default     = 3
}

variable "record_ttl_days" {
  description = "Days to keep task records (DynamoDB TTL) and result files (S3 lifecycle)"
  type        = number
  default     = 30
}

variable "alert_email" {
  description = "Email that receives alarm notifications via SNS (empty = no subscription)"
  type        = string
  default     = ""
}
