output "load_balancer_dns_name" {
  description = "Point your DNS record (CNAME/alias) for the certificate's hostname at this name."
  value       = aws_lb.this.dns_name
}

output "evidence_bucket" {
  description = "S3 bucket holding uploaded evidence."
  value       = aws_s3_bucket.evidence.id
}

output "database_endpoint" {
  description = "Private RDS endpoint."
  value       = aws_db_instance.this.address
}

output "migrate_command" {
  description = "Run database migrations as a one-off task before (or after) each release."
  value = join(" ", [
    "aws ecs run-task --cluster ${aws_ecs_cluster.this.name} --launch-type FARGATE",
    "--task-definition ${aws_ecs_task_definition.api.family}",
    "--network-configuration 'awsvpcConfiguration={subnets=[${join(",", aws_subnet.private[*].id)}],securityGroups=[${aws_security_group.app.id}],assignPublicIp=DISABLED}'",
    "--overrides '{\"containerOverrides\":[{\"name\":\"api\",\"command\":[\"compliance-center\",\"migrate\"]}]}'",
  ])
}
