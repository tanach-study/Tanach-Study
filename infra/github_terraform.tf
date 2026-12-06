# The role the Terraform workflow assumes to plan and apply. It predates
# Terraform and was imported, so its trust policy and permissions mirror what was
# in the account. It has AdministratorAccess, and who can reach it is the most
# sensitive thing in the account: it trusts the GitHub OIDC provider only for
# this repository's `production` environment, and only from `main`. The
# `production` environment (created by hand in GitHub, limited to `main`, with
# the maintainer as required reviewer) is what stops a collaborator from running
# an apply on their own.
#
# Terraform now manages the role that Terraform itself runs as, so a bad edit
# here can lock the workflow out. Do not weaken the trust policy, and if a plan
# ever shows this role being replaced or destroyed, do not apply: the role has
# prevent_destroy, so the plan will fail instead, which is the point.

import {
  to = aws_iam_role.github_terraform
  id = "github-actions-terraform"
}

import {
  to = aws_iam_role_policy_attachment.github_terraform_admin
  id = "github-actions-terraform/arn:aws:iam::aws:policy/AdministratorAccess"
}

data "aws_iam_policy_document" "terraform_trust" {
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

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:ref"
      values   = ["refs/heads/main"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:environment:production"]
    }
  }
}

resource "aws_iam_role" "github_terraform" {
  name                 = "github-actions-terraform"
  assume_role_policy   = data.aws_iam_policy_document.terraform_trust.json
  max_session_duration = 3600

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_iam_role_policy_attachment" "github_terraform_admin" {
  role       = aws_iam_role.github_terraform.name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"

  lifecycle {
    prevent_destroy = true
  }
}
