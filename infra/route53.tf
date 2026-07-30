# Optional Route 53 A record -> the box's Elastic IP. Only created when the domain's hosted
# zone lives in Route 53 (var.route53_zone_id set); otherwise point the domain at the
# `public_ip` output via your registrar/DNS provider.
resource "aws_route53_record" "jae" {
  count = var.route53_zone_id != "" ? 1 : 0

  zone_id = var.route53_zone_id
  name    = var.domain
  type    = "A"
  ttl     = 300
  records = [aws_eip.jae.public_ip]
}
