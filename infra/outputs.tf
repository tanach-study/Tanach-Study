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

output "app_public_dns" {
  description = "The server's public DNS name; CloudFront's origin"
  value       = aws_eip.app.public_dns
}

output "staging_certificate_validation_records" {
  description = "DNS records to add at the DNS provider to validate the staging certificate"
  value = [
    for o in aws_acm_certificate.staging.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}

output "staging_cloudfront_domain" {
  description = "Point the staging hostname's CNAME at this"
  value       = aws_cloudfront_distribution.staging.domain_name
}

output "wildcard_certificate_validation_records" {
  description = "DNS records to add at the DNS provider to validate the wildcard certificate"
  value = [
    for o in aws_acm_certificate.wildcard.domain_validation_options : {
      name  = o.resource_record_name
      type  = o.resource_record_type
      value = o.resource_record_value
    }
  ]
}
