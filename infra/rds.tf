# RDS Postgres for JAE: single-AZ db.t4g.micro, not publicly accessible, SG-locked to the box.
resource "random_password" "rds" {
  length  = 32
  special = false # alphanumeric only — keeps DATABASE_URL free of characters that need URL-encoding
}

resource "aws_db_subnet_group" "jae" {
  name       = "jae-db"
  subnet_ids = data.aws_subnets.default.ids

  tags = { Name = "jae-db" }
}

resource "aws_db_instance" "jae" {
  identifier     = "jae"
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.db_instance_class

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true

  db_name  = "jae"
  username = "jae"
  password = random_password.rds.result
  port     = 5432

  db_subnet_group_name   = aws_db_subnet_group.jae.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false
  multi_az               = false

  backup_retention_period = 7
  # Real data lives here now: keep a final snapshot on destroy and block accidental deletion.
  # (deletion_protection=true makes `terraform destroy` error until you flip it back to false.)
  skip_final_snapshot       = false
  final_snapshot_identifier = "jae-final-snapshot"
  deletion_protection       = true

  auto_minor_version_upgrade = true

  tags = { Name = "jae-db" }
}
