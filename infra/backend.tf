# Terraform's state (what it has created) lives in this S3 bucket. Create the
# bucket once by hand; see README.md. Bucket names are global, so change the
# name here if this one is taken.
terraform {
  backend "s3" {
    bucket       = "tanachstudy-terraform-state"
    key          = "infra/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true # lock with a file in the bucket; no DynamoDB table needed
  }
}
