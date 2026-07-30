# IAM instance role for the JAE box: read access to /jae/* SSM params (+ decrypt via the
# account's default SSM KMS key) and AmazonSSMManagedInstanceCore for keyless Session Manager
# access (no open SSH port needed).
data "aws_iam_policy_document" "jae_ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "jae_ec2" {
  name               = "jae-ec2"
  assume_role_policy = data.aws_iam_policy_document.jae_ec2_assume.json
}

data "aws_iam_policy_document" "jae_ssm_read" {
  statement {
    sid = "ReadJaeParams"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameters",
      "ssm:GetParametersByPath",
    ]
    resources = ["arn:aws:ssm:*:*:parameter/jae/*"]
  }

  # `data.aws_kms_alias.ssm` (alias/aws/ssm) would resolve at plan time and fail `apply` on a
  # pristine account/region where the AWS-managed SSM key hasn't been lazily created yet. Grant
  # decrypt on any key, gated to only the calls SSM itself makes on this role's behalf -- the
  # standard no-plan-time-key-ARN pattern, still least-privilege via ViaService.
  statement {
    sid       = "DecryptSsmSecureStrings"
    actions   = ["kms:Decrypt"]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "jae_ssm_read" {
  name   = "jae-ssm-read"
  role   = aws_iam_role.jae_ec2.id
  policy = data.aws_iam_policy_document.jae_ssm_read.json
}

resource "aws_iam_role_policy_attachment" "jae_ssm_core" {
  role       = aws_iam_role.jae_ec2.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "jae" {
  name = "jae-ec2"
  role = aws_iam_role.jae_ec2.name
}
