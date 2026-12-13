terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

# Credentials are never written here. Terraform reads them from your own machine
# (run "aws configure" once, or set AWS_PROFILE).
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = "sa-services-tracker"
      ManagedBy = "terraform"
    }
  }
}
