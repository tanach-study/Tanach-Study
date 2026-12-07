data "aws_iam_policy_document" "ec2_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app" {
  name               = "tanach-study-app"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

resource "aws_iam_role_policy_attachment" "app_ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "app" {
  statement {
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = [aws_ecr_repository.server.arn]
  }

  statement {
    actions = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = [
      "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.ssm_parameter_path}",
      "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.ssm_parameter_path}/*",
    ]
  }

  # Datadog secrets, read by tanach-deploy to start the Agent
  statement {
    actions = ["ssm:GetParameter", "ssm:GetParameters"]
    resources = [
      "arn:aws:ssm:${var.region}:${data.aws_caller_identity.current.account_id}:parameter${var.datadog_ssm_parameter_path}/*",
    ]
  }

  # TEMPORARY: lets tanach-db-migrate (run by the Database migration workflow)
  # set the new database's master password and swap the instances' names. Remove
  # it, with that workflow and script, once the old database is gone.
  statement {
    actions = ["rds:DescribeDBInstances", "rds:ModifyDBInstance"]
    resources = [for id in ["studydata", "studydata-new", "studydata-old"] :
    "arn:aws:rds:${var.region}:${data.aws_caller_identity.current.account_id}:db:${id}"]
  }

  statement {
    actions   = ["kms:Decrypt"]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }

  dynamic "statement" {
    for_each = length(var.s3_bucket_names) > 0 ? [1] : []

    content {
      actions   = ["s3:ListBucket"]
      resources = [for b in var.s3_bucket_names : "arn:aws:s3:::${b}"]
    }
  }

  dynamic "statement" {
    for_each = length(var.s3_bucket_names) > 0 ? [1] : []

    content {
      actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      resources = [for b in var.s3_bucket_names : "arn:aws:s3:::${b}/*"]
    }
  }
}

resource "aws_iam_role_policy" "app" {
  name   = "tanach-study-app"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.app.json
}

resource "aws_iam_instance_profile" "app" {
  name = "tanach-study-app"
  role = aws_iam_role.app.name
}
