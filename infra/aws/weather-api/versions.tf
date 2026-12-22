terraform {
  required_version = ">= 1.8"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # The Express Mode service needs 6.23; ../terraform is still on 5.x,
      # which is one reason this is its own configuration.
      version = "~> 6.23"
    }
  }

  # Where state is kept is passed at init time:
  #   terraform init -backend-config=environments/<name>.backend.hcl
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = "CHART"
      Component   = "weather-api"
      Environment = var.environment
      ManagedBy   = "terraform"
      Repository  = "CHART-Scope/CHART"
    }
  }
}
