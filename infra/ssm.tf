# SSM Parameter Store params Terraform owns. deploy/fetch-secrets.sh reads exactly four
# SecureString params — /jae/ENCRYPTION_KEY, /jae/JWT_SECRET, /jae/SECRET_KEY, /jae/DATABASE_URL
# — but only DATABASE_URL is composable from Terraform-known values (the RDS endpoint + the
# generated password). The other three are app secrets with no safe Terraform-native source, so
# they are NOT managed here: the operator creates them out-of-band via `aws ssm put-parameter`
# per deploy/README.md, keeping plaintext out of Terraform state. The IAM policy in iam.tf
# already grants read on all of /jae/*, so no Terraform change is needed when they're added.
resource "aws_ssm_parameter" "database_url" {
  name        = "/jae/DATABASE_URL"
  description = "Postgres connection string for the jae app (psycopg v3 driver)."
  type        = "SecureString"
  value       = "postgresql+psycopg://${aws_db_instance.jae.username}:${random_password.rds.result}@${aws_db_instance.jae.address}:5432/${aws_db_instance.jae.db_name}"

  tags = { Name = "jae-database-url" }
}

# NOTE: fetch-secrets.sh does NOT read the domain from SSM — it takes it as a CLI arg / the
# JAE_DOMAIN env var (bootstrap.sh passes it through from user_data, sourced from var.domain
# directly; see user_data.sh.tftpl). This parameter exists purely for operator visibility/audit
# in the /jae/* namespace and is not read by any deploy script.
resource "aws_ssm_parameter" "domain" {
  name        = "/jae/DOMAIN"
  description = "Domain the box serves JAE on (informational — deploy scripts get this via JAE_DOMAIN, not this param)."
  type        = "String"
  value       = var.domain

  tags = { Name = "jae-domain" }
}
