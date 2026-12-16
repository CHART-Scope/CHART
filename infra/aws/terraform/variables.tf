variable "region" {
  description = "AWS region for the host and the buckets."
  type        = string
}

variable "environment" {
  description = "Name of this deployment, used as a tag (for example sandbox, production)."
  type        = string
}

variable "model_bucket" {
  description = "Bucket for model artifacts, precomputed outlooks, the ERA5 cache and media. Bucket names are global; pick your own."
  type        = string
}

variable "actions_bucket" {
  description = "Bucket the publish-actions workflow writes the action feed to."
  type        = string
}

variable "agent_bucket" {
  description = "Bucket for the agent's retrieval corpus."
  type        = string
}

variable "backup_bucket" {
  description = "Bucket for nightly database dumps."
  type        = string
}

variable "host_name_tag" {
  description = "Name tag of the EC2 instance that runs the compose stack."
  type        = string
}

variable "host_role_name" {
  description = "IAM role attached to that instance (its instance profile)."
  type        = string
}

variable "deploy_dir" {
  description = "Directory on the host holding docker-compose.yml and .env.prod."
  type        = string
  default     = "/home/ubuntu/chart-deploy/aws"
}

variable "github_repository" {
  description = "owner/name of the GitHub repository whose workflows may publish the action feed."
  type        = string
}

variable "github_branches" {
  description = "Branches whose workflow runs may assume the publisher role."
  type        = list(string)
  default     = ["main"]
}
