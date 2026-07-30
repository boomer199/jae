output "public_ip" {
  description = "Elastic IP attached to the JAE box. Point DNS here if route53_zone_id is unset."
  value       = aws_eip.jae.public_ip
}

output "rds_endpoint" {
  description = "RDS Postgres endpoint (host:port)."
  value       = aws_db_instance.jae.endpoint
}

output "instance_id" {
  description = "EC2 instance id of the JAE box."
  value       = aws_instance.jae.id
}

output "ssm_connect" {
  description = "Ready-to-paste command to open an SSM Session Manager shell on the box."
  value       = "aws ssm start-session --target ${aws_instance.jae.id}"
}
