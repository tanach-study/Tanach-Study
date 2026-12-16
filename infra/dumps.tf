# The daily content dump for testing (`manage.py export_content`, run by the
# tanach-export-content timer on the server). It holds the site's content only,
# never user data (see tssite/content_export.py).
#
# The bucket is private: every kind of public access is blocked, there is no
# website configuration (the dotted name is just a name), versioning is off (a
# deleted dump is gone, and the lifecycle rule below keeps only the last week),
# and objects are encrypted at rest. The app's instance role may only write under
# the prefix; reading is the separate `dump_read` policy, attached by a person.

resource "aws_s3_bucket" "dumps" {
  bucket = var.dump_bucket_name
}

resource "aws_s3_bucket_ownership_controls" "dumps" {
  bucket = aws_s3_bucket.dumps.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "dumps" {
  bucket                  = aws_s3_bucket.dumps.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "dumps" {
  bucket = aws_s3_bucket.dumps.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Versioning is deliberately not enabled: with no aws_s3_bucket_versioning
# resource the bucket stays unversioned, so the expiry below really deletes.

resource "aws_s3_bucket_lifecycle_configuration" "dumps" {
  bucket = aws_s3_bucket.dumps.id

  rule {
    id     = "keep-a-week-of-dumps"
    status = "Enabled"

    filter {
      prefix = var.dump_prefix
    }

    expiration {
      days = var.dump_days_to_keep
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "dumps_bucket" {
  statement {
    sid       = "TLSOnly"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.dumps.arn, "${aws_s3_bucket.dumps.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "dumps" {
  bucket = aws_s3_bucket.dumps.id
  policy = data.aws_iam_policy_document.dumps_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.dumps]
}

# The server writes the dump: put objects under the prefix, and list the bucket
# under that prefix. Nothing else in the bucket, and no read or delete.
data "aws_iam_policy_document" "app_dumps" {
  statement {
    sid = "WriteDumps"
    actions = [
      "s3:PutObject",
      "s3:AbortMultipartUpload",
    ]
    resources = ["${aws_s3_bucket.dumps.arn}/${var.dump_prefix}*"]
  }

  statement {
    sid       = "ListDumps"
    actions   = ["s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [aws_s3_bucket.dumps.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${var.dump_prefix}*"]
    }
  }
}

resource "aws_iam_role_policy" "app_dumps" {
  name   = "tanach-study-app-dumps"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.app_dumps.json
}

# For a person or a tool that fetches the dumps (to load them locally). Nothing
# here attaches it and no access key is made: attach it to your own IAM user or
# role, or to a role you assume.
data "aws_iam_policy_document" "dump_read" {
  statement {
    sid       = "ReadDumps"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.dumps.arn}/${var.dump_prefix}*"]
  }

  statement {
    sid       = "ListDumps"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.dumps.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${var.dump_prefix}*"]
    }
  }
}

resource "aws_iam_policy" "dump_read" {
  name        = "tanach-study-dump-read"
  description = "Read-only access to the daily content dumps in ${var.dump_bucket_name}"
  policy      = data.aws_iam_policy_document.dump_read.json
}
