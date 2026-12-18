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

output "cloudfront_domain" {
  value = aws_cloudfront_distribution.site.domain_name
}

output "origin_host" {
  value = local.origin_host
}

output "origin_verify_secret" {
  description = "Secret holding the X-Origin-Verify value; the deploy script appends it to the runtime env."
  value       = aws_secretsmanager_secret.origin_verify.name
}

output "deployer_role_arn" {
  description = "Set as the AWS_DEPLOY_ROLE_ARN repository variable."
  value       = aws_iam_role.deployer.arn
}

output "runtime_env_secret" {
  value = aws_secretsmanager_secret.runtime_env.name
}

output "dns_records_to_create" {
  description = "When the zone is in another account: the records to create there, in order."
  value = var.manage_dns ? [] : concat(
    [for o in(var.serve_through_cloudfront ? aws_acm_certificate.site[0].domain_validation_options : []) : {
      step  = "1 certificate validation (before the first apply finishes)"
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }],
    [{
      step  = "1 origin record"
      name  = local.origin_host
      type  = "A"
      value = data.aws_instance.host.public_ip
    }],
    [{
      step  = "2 public name, when switching to CloudFront"
      name  = var.domain_name
      type  = "A and AAAA alias (or CNAME on a subdomain)"
      value = aws_cloudfront_distribution.site.domain_name
    }],
  )
}

output "climate_acquirer_role_arn" {
  description = "Set as the AWS_CLIMATE_ACQUIRE_ROLE_ARN repository variable."
  value       = aws_iam_role.climate_acquirer.arn
}
