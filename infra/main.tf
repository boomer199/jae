# EC2 box + Elastic IP + security groups for the JAE single-instance deploy. Uses the account's
# default VPC/subnets (lean: no dedicated VPC — see spec §15 "out of scope").
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# Latest Ubuntu 24.04 LTS arm64 AMI, published by Canonical as a public SSM parameter.
data "aws_ssm_parameter" "ubuntu_ami" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id"
}

locals {
  # Deterministic pick of one default-VPC subnet for the instance (all default-VPC subnets are
  # public — auto-assign-public-IP + a route to the IGW).
  subnet_id = sort(data.aws_subnets.default.ids)[0]
}

# --- security groups --------------------------------------------------------------------------

resource "aws_security_group" "web" {
  name        = "jae-web"
  description = "JAE box: HTTPS/HTTP from anywhere, SSH only if allow_ssh_cidr is set"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTP (redirects to HTTPS via Caddy)"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  dynamic "ingress" {
    for_each = var.allow_ssh_cidr != "" ? [var.allow_ssh_cidr] : []
    content {
      description = "SSH (fallback; SSM Session Manager is the primary access path)"
      from_port   = 22
      to_port     = 22
      protocol    = "tcp"
      cidr_blocks = [ingress.value]
    }
  }

  egress {
    description = "all outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "jae-web" }
}

resource "aws_security_group" "rds" {
  name        = "jae-rds"
  description = "JAE RDS: Postgres from the web SG only"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Postgres from the JAE box"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.web.id]
  }

  egress {
    description = "all outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "jae-rds" }
}

# --- EC2 + EIP ---------------------------------------------------------------------------------

resource "aws_instance" "jae" {
  ami                         = data.aws_ssm_parameter.ubuntu_ami.value
  instance_type               = var.instance_type
  subnet_id                   = local.subnet_id
  vpc_security_group_ids      = [aws_security_group.web.id]
  iam_instance_profile        = aws_iam_instance_profile.jae.name
  associate_public_ip_address = true

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    domain       = var.domain
    github_repo  = var.github_repo
    github_token = var.github_token
  })
  # user_data changes (e.g. a new github_token) don't force a rebuild by default; that's
  # intentional — re-running it by hand over SSM is cheaper than replacing the box.

  # The auto-bootstrap path (github_token set) runs bootstrap.sh -> fetch-secrets.sh, which
  # requires /jae/DATABASE_URL (and thus RDS) to already exist. Without this, the instance can
  # boot and run user_data before the param is created, and bootstrap fails. No cycle: neither
  # aws_ssm_parameter.database_url nor aws_db_instance.jae reference aws_instance.jae.
  depends_on = [aws_ssm_parameter.database_url]

  tags = { Name = "jae" }
}

resource "aws_eip" "jae" {
  instance = aws_instance.jae.id
  domain   = "vpc"

  tags = { Name = "jae" }
}
