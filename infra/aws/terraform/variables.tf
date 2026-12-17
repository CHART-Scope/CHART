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

variable "domain_name" {
  description = "Public name of the site, hosted in Route 53 in this account."
  type        = string
}

variable "origin_subdomain" {
  description = "Subdomain for the host as CloudFront's origin (for example origin → origin.<domain>)."
  type        = string
  default     = "origin"
}

variable "host_security_group_name" {
  description = "Name of the host's existing security group (adopted)."
  type        = string
}

variable "github_deploy_environment" {
  description = "GitHub environment whose deploy jobs may assume the deployer role."
  type        = string
  default     = "dev"
}

variable "serve_through_cloudfront" {
  description = "Point the public name at CloudFront (second apply of the cutover)."
  type        = bool
  default     = false
}

variable "restrict_origin_to_cloudfront" {
  description = "Admit HTTPS to the host only from CloudFront's address list (second apply of the cutover)."
  type        = bool
  default     = false
}

variable "manage_dns" {
  description = "Whether the domain's Route 53 zone is in this account. When false, the DNS records to create are outputs."
  type        = bool
  default     = true
}

variable "origin_host_override" {
  description = "Origin name for CloudFront when the zone is elsewhere; default is the host's sslip.io name."
  type        = string
  default     = null
}
