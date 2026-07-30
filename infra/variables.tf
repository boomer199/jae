# Input variables for the JAE infra stack. See terraform.tfvars.example for a documented
# starting point; only `domain` is required.
variable "region" {
  description = "AWS region to deploy into."
  type        = string
  default     = "us-east-1"
}

variable "domain" {
  description = "Domain (or subdomain) that will point at the box, e.g. jae.example.com. Used for Caddy's automatic HTTPS and (optionally) the Route 53 A record."
  type        = string
}

variable "instance_type" {
  description = "EC2 instance type for the JAE box. Must be ARM64 (Graviton) to match the Ubuntu 24.04 arm64 AMI."
  type        = string
  default     = "t4g.small"
}

variable "db_instance_class" {
  description = "RDS instance class for the Postgres database."
  type        = string
  default     = "db.t4g.micro"
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone id to create the A record in. Leave empty (\"\") to skip managing DNS in Terraform — point the domain at the Elastic IP output yourself via your registrar/DNS provider."
  type        = string
  default     = ""
}

variable "allow_ssh_cidr" {
  description = "CIDR block allowed to reach port 22 on the box. Leave empty (\"\") to open no SSH port at all — access is via SSM Session Manager only."
  type        = string
  default     = ""
}

variable "github_repo" {
  description = "HTTPS URL of the JAE git repo, cloned into /opt/jae by user_data when github_token is set."
  type        = string
  default     = "https://github.com/boomer199/jae.git"
}

variable "github_token" {
  description = "Optional GitHub token (e.g. a fine-grained PAT with read access to the repo) used by user_data to clone the private repo and run deploy/bootstrap.sh automatically. Leave empty (\"\") to skip auto-clone/bootstrap — the runbook (deploy/README.md) then covers connecting via SSM, cloning by hand, and running bootstrap.sh yourself."
  type        = string
  default     = ""
  sensitive   = true
}
