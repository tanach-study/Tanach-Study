import {
  to = aws_iam_openid_connect_provider.github
  id = "arn:aws:iam::396299985109:oidc-provider/token.actions.githubusercontent.com"
}

# GitHub's OIDC provider, which every role below trusts. It predates Terraform
# and was imported. thumbprint_list is left to AWS: it no longer checks one for
# GitHub's provider.
# The provider's ARN, built from the account ID rather than read from the
# resource above. The trust policies of every role below use it, and a policy
# that depends on the resource's own attribute is "known after apply" whenever
# the resource has a pending change, which would hide a real change to a role's
# trust policy (the Terraform role's included) from the plan.
locals {
  github_oidc_provider_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/token.actions.githubusercontent.com"
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]

  lifecycle {
    prevent_destroy = true
  }
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.github_oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:ref:refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "github_ci" {
  name               = "github-actions-image-push"
  assume_role_policy = data.aws_iam_policy_document.github_trust.json
}

data "aws_iam_policy_document" "push_image" {
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages",
      "ecr:GetDownloadUrlForLayer",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = [aws_ecr_repository.server.arn]
  }
}

resource "aws_iam_role_policy" "push_image" {
  name   = "push-server-image"
  role   = aws_iam_role.github_ci.id
  policy = data.aws_iam_policy_document.push_image.json
}
