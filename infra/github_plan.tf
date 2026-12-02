# Read-only role for `terraform plan` on pull requests (see terraform.yml). Plan
# runs the pull request's own Terraform, so this role must not be able to change
# anything, and must not be able to read secrets either. It trusts the
# `pull_request` OIDC subject: any pull request from a branch of this repository
# (pull requests from forks get no token). The apply-capable role
# (`github-actions-terraform`) is separate, made by hand, and only reachable from
# `main` through the approval-gated `production` environment.

data "aws_iam_policy_document" "plan_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:pull_request"]
    }
  }
}

resource "aws_iam_role" "github_plan" {
  name               = "github-actions-terraform-plan"
  assume_role_policy = data.aws_iam_policy_document.plan_trust.json
}

# Describe/List/Get on everything, which is what a plan's refresh needs.
resource "aws_iam_role_policy_attachment" "plan_read_only" {
  role       = aws_iam_role.github_plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

# ReadOnlyAccess also lets a role read data (S3 objects, parameters, table items).
# Take that back, except for the one thing plan needs: the state file. An explicit
# deny wins over the allow above.
data "aws_iam_policy_document" "plan_deny_data" {
  statement {
    sid     = "OnlyTheStateObject"
    effect  = "Deny"
    actions = ["s3:GetObject*"]
    not_resources = [
      "arn:aws:s3:::tanachstudy-terraform-state/infra/terraform.tfstate",
    ]
  }

  # The state bucket is versioned: older versions are not needed and may hold
  # values that have since been rotated out of the configuration.
  statement {
    sid       = "NoOldStateVersions"
    effect    = "Deny"
    actions   = ["s3:GetObjectVersion"]
    resources = ["*"]
  }

  statement {
    sid    = "NoParameterValues"
    effect = "Deny"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameters",
      "ssm:GetParametersByPath",
      "ssm:GetParameterHistory",
    ]
    resources = [
      "arn:aws:ssm:*:${data.aws_caller_identity.current.account_id}:parameter${var.ssm_parameter_path}",
      "arn:aws:ssm:*:${data.aws_caller_identity.current.account_id}:parameter${var.ssm_parameter_path}/*",
      "arn:aws:ssm:*:${data.aws_caller_identity.current.account_id}:parameter${var.datadog_ssm_parameter_path}",
      "arn:aws:ssm:*:${data.aws_caller_identity.current.account_id}:parameter${var.datadog_ssm_parameter_path}/*",
    ]
  }

  statement {
    sid       = "NoOtherDataReads"
    effect    = "Deny"
    actions   = ["secretsmanager:GetSecretValue", "dynamodb:BatchGetItem", "dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "plan_deny_data" {
  name   = "deny-data-reads"
  role   = aws_iam_role.github_plan.id
  policy = data.aws_iam_policy_document.plan_deny_data.json
}
