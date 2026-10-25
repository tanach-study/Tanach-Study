# Lets GitHub Actions in this repo get short-lived AWS credentials without any
# stored access keys. Only one OIDC provider per URL is allowed in an AWS
# account; if the account already has one, import it instead (see README.md).
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Only runs on this repository's master branch can assume the role.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:ref:refs/heads/master"]
    }
  }
}

resource "aws_iam_role" "github_ci" {
  name               = "github-actions-image-push"
  assume_role_policy = data.aws_iam_policy_document.github_trust.json
}

# CI may log in to ECR and push to the one repository, and do nothing else.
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
