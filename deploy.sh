#!/bin/bash

# Deployment script for Phase 3: AWS Lambda + SQS

set -e  # Exit on error

echo "=========================================="
echo "Phase 3: Deploying to AWS Lambda + SQS"
echo "=========================================="

# Check if Terraform is installed
if ! command -v terraform &> /dev/null; then
    echo "ERROR: Terraform is not installed. Please install it first."
    echo "Visit: https://www.terraform.io/downloads"
    exit 1
fi

# Check if AWS CLI is configured
if ! aws sts get-caller-identity &> /dev/null; then
    echo "ERROR: AWS credentials not configured. Run 'aws configure'"
    exit 1
fi

# Navigate to terraform directory
cd terraform

echo "1. Initializing Terraform..."
terraform init

echo "2. Planning deployment..."
terraform plan -out=tfplan

echo "3. Applying configuration..."
terraform apply tfplan

echo "=========================================="
echo "Deployment complete!"
echo "=========================================="

echo ""
echo "Next steps:"
echo "1. Get queue URL: aws sqs list-queues --region us-east-1"
echo "2. Send test message:"
echo "   aws sqs send-message --queue-url <QUEUE_URL> --message-body '{\"task_type\": \"uppercase\", \"data\": \"hello\"}' --region us-east-1"
echo "3. Check logs:"
echo "   aws logs tail /aws/lambda/serverless-task-processor --follow --region us-east-1"

# Print outputs
echo ""
echo "Terraform Outputs:"
terraform output
