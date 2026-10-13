#!/usr/bin/env bash
# Deploy the stack with Terraform.
#   ./deploy.sh                      # no email alerts
#   ./deploy.sh you@example.com      # alarms email you (confirm the AWS email first)
set -euo pipefail

command -v terraform >/dev/null || { echo "Terraform is not installed: https://developer.hashicorp.com/terraform/install"; exit 1; }
aws sts get-caller-identity >/dev/null || { echo "AWS credentials not configured. Run: aws configure"; exit 1; }

cd "$(dirname "$0")/terraform"
terraform init -input=false
terraform apply -var="alert_email=${1:-}"

echo
echo "Deployed. Try it:  python scripts/send_tasks.py"
echo "Tear down when done:  cd terraform && terraform destroy"
