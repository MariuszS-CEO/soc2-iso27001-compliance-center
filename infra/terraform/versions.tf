terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }

  # Remote state is strongly recommended: the state file contains the database URL secret value.
  # Use an encrypted, versioned S3 bucket with state locking, for example:
  #
  # backend "s3" {
  #   bucket       = "your-org-terraform-state"
  #   key          = "compliance-center/prod.tfstate"
  #   region       = "eu-central-1"
  #   encrypt      = true
  #   use_lockfile = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Application = "compliance-center"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
