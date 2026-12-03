output "app_public_ip" {
  description = "Elastic IP of the app instance -- this is the public URL"
  value       = aws_eip.app.public_ip
}

output "rds_endpoint" {
  description = "RDS Postgres endpoint (host:port), reachable only from the app instance"
  value       = aws_db_instance.postgres.endpoint
}

output "rds_database_url" {
  description = "Full LEARNCODE_DATABASE_URL for the app"
  value       = "postgresql+psycopg://learncode:${random_password.db.result}@${aws_db_instance.postgres.endpoint}/learncode"
  sensitive   = true
}

output "deploy_bucket" {
  description = "S3 bucket the app code is uploaded to before being pulled onto the instance"
  value       = aws_s3_bucket.deploy.bucket
}

output "instance_id" {
  description = "EC2 instance id, for ssm:SendCommand targets"
  value       = aws_instance.app.id
}
