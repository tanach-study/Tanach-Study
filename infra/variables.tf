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
