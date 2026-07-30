# Terraform + AWS provider setup for the JAE single-box deploy (infra/). Region is a variable
# so the whole stack can be redeployed elsewhere; state is local (see README for the caveat).
terraform {
  required_version = ">= 1.5"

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

provider "aws" {
  region = var.region
}
