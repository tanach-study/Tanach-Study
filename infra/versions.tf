terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }

    # Only for ephemeral random_password: the new database's first master
    # password, which never reaches state or any file.
    random = {
      source  = "hashicorp/random"
      version = "~> 3.7"
    }
  }
}
