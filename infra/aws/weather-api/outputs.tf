output "climate_bucket" {
  description = "Set as the AWS_CLIMATE_BUCKET repository variable in expertanalytics/chart_weather."
  value       = aws_s3_bucket.climate.id
}

output "service_arn" {
  value = aws_ecs_express_gateway_service.api.service_arn
}

output "endpoints" {
  description = "The API's public addresses."
  value       = [for path in aws_ecs_express_gateway_service.api.ingress_paths : path.endpoint]
}
