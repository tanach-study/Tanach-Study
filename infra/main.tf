provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "tanach-study"
      ManagedBy = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}
