output "host_instance_id" {
  value = data.aws_instance.host.id
}

output "backup_bucket" {
  value = aws_s3_bucket.this["backups"].id
}

output "host_s3_policy_arn" {
  value = aws_iam_policy.host_s3.arn
}

output "actions_publisher_role_arn" {
  description = "Set as the AWS_ACTIONS_PUBLISH_ROLE_ARN repository variable."
  value       = aws_iam_role.actions_publisher.arn
}
