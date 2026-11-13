output "account_id" {
  value = data.aws_caller_identity.current.account_id
}

output "ecr_repository_url" {
  description = "Image name prefix: <this>:<tag>"
  value       = aws_ecr_repository.server.repository_url
}

output "github_ci_role_arn" {
  description = "The role GitHub Actions assumes (role-to-assume)"
  value       = aws_iam_role.github_ci.arn
}

output "app_instance_id" {
  value = aws_instance.app.id
}

output "app_private_ip" {
  value = aws_instance.app.private_ip
}

output "github_deploy_role_arn" {
  description = "The role the Deploy workflow assumes"
  value       = aws_iam_role.github_deploy.arn
}
