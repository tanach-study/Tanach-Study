variable "region" {
  description = "AWS region for everything"
  type        = string
  default     = "us-east-1"
}

variable "github_repo" {
  description = "The GitHub repository allowed to assume the CI role, as owner/name"
  type        = string
  default     = "tanach-study/Tanach-Study"
}

variable "ecr_images_to_keep" {
  description = "How many images the ECR repository keeps; older ones are deleted"
  type        = number
  default     = 10
}

variable "instance_type" {
  description = "EC2 instance type for the app server"
  type        = string
  default     = "t3.small"
}

variable "availability_zone" {
  description = "Zone for the app server; same as the RDS instance to avoid cross-zone traffic"
  type        = string
  default     = "us-east-1a"
}

variable "ssm_parameter_path" {
  description = "Parameter Store path prefix holding the app's environment variables"
  type        = string
  default     = "/tanach-study/prod"
}

variable "datadog_ssm_parameter_path" {
  description = "Parameter Store path prefix for Datadog secrets (DD_API_KEY, DD_POSTGRES_PASSWORD). Deliberately not under ssm_parameter_path: everything there becomes an environment variable of the app container"
  type        = string
  default     = "/tanach-study/datadog"
}

variable "datadog_firehose_url" {
  description = "Datadog log intake for Firehose. This one is for the US1 site (datadoghq.com)"
  type        = string
  default     = "https://aws-kinesis-http-intake.logs.datadoghq.com/v1/input"
}

variable "s3_bucket_names" {
  description = "Buckets the app server may read and write (the raw bucket the admin uploads to)"
  type        = list(string)
  default     = ["raw.tanachstudy.com"]
}

variable "certificate_domain" {
  description = "Name on the certificate CloudFront serves; a wildcard covers every hostname under it"
  type        = string
  default     = "*.tanachstudy.com"
}

variable "hostnames" {
  description = "The hostnames CloudFront serves; each also needs a CNAME at the DNS provider and an entry in HOST"
  type        = list(string)
  default     = ["www.tanachstudy.com"]
}

variable "hsts_max_age_seconds" {
  description = "Strict-Transport-Security max-age. Start low (a day) and raise it to a year once HTTPS is known to work on every hostname; browsers remember it for this long"
  type        = number
  default     = 86400
}

variable "db_instance_class" {
  description = "Instance class of the production database. Graviton burstable; the retired original was db.t3.micro"
  type        = string
  default     = "db.t4g.micro"
}

variable "dump_bucket_name" {
  description = "Private bucket for the daily content dump (db-dumps/). The dots are just a name: it has no website hosting and no public access"
  type        = string
  default     = "dev.tanachstudy.com"
}

variable "dump_prefix" {
  description = "Key prefix of the dumps in the bucket; the app role may write only here"
  type        = string
  default     = "db-dumps/"
}

variable "dump_days_to_keep" {
  description = "Days a dump is kept. A dump a day, so 8 keeps the last 7 plus the one being replaced"
  type        = number
  default     = 8
}
