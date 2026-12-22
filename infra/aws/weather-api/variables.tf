variable "region" {
  description = "AWS region for the service and the bucket."
  type        = string
}

variable "environment" {
  description = "Name of this deployment, used as a tag."
  type        = string
}

variable "climate_bucket" {
  description = "Bucket for the daily ERA5-Land store and the static layers. Bucket names are global; pick your own."
  type        = string
}

variable "service_name" {
  description = "Name of the ECS service. The deploy workflow in expertanalytics/chart_weather expects chart-weather."
  type        = string
  default     = "chart-weather"
}

variable "ecr_repository" {
  description = "Existing ECR repository the deploy workflow pushes the image to."
  type        = string
  default     = "chart-weather"
}

variable "deployer_role_name" {
  description = "Existing role the deploy workflow signs in as with OIDC."
  type        = string
  default     = "chart-weather-deployer"
}

variable "cpu" {
  description = "CPU units per task (1024 is one vCPU)."
  type        = number
  default     = 1024
}

variable "memory" {
  description = "MiB per task. The API's limits on large requests are sized for 3 GiB."
  type        = number
  default     = 3072
}

variable "max_tasks" {
  description = "Most tasks to run at once; one always runs."
  type        = number
  default     = 2
}
