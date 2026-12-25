# CloudFront access logs -> Amazon Data Firehose -> Datadog (US1).
#
# CloudFront standard logging (v2) hands each log line of both distributions
# (the site, and the CDN at cdn.tanachstudy.com) to one Firehose stream,
# which batches and forwards them to Datadog's log intake. Nothing here uses
# CloudWatch metrics. The Datadog Agent on the server is started by
# files/tanach-deploy.sh, not by Terraform.
#
# The API key is deliberately not managed here. Terraform records every value it
# sends to AWS in the state, and the Firehose HTTP endpoint's access_key has no
# write-only variant, so managing it would put the key in the state. Instead the
# stream is created without a key and the key is set by hand, once, from
# Parameter Store (see "Datadog" in infra/README.md). Terraform ignores it.

# Firehose keeps whatever Datadog refused or could not take in this bucket, so a
# Datadog outage does not lose logs outright. Two weeks is plenty to notice.
resource "aws_s3_bucket" "firehose_backup" {
  bucket = "tanach-study-firehose-backup-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "firehose_backup" {
  bucket                  = aws_s3_bucket.firehose_backup.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "firehose_backup" {
  bucket = aws_s3_bucket.firehose_backup.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "firehose_backup" {
  bucket = aws_s3_bucket.firehose_backup.id

  rule {
    id     = "expire-failed-deliveries"
    status = "Enabled"

    filter {}

    expiration {
      days = 14
    }
  }
}

data "aws_iam_policy_document" "firehose_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["firehose.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "sts:ExternalId"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

data "aws_iam_policy_document" "firehose" {
  statement {
    actions = [
      "s3:AbortMultipartUpload",
      "s3:GetBucketLocation",
      "s3:GetObject",
      "s3:ListBucket",
      "s3:ListBucketMultipartUploads",
      "s3:PutObject",
    ]
    resources = [
      aws_s3_bucket.firehose_backup.arn,
      "${aws_s3_bucket.firehose_backup.arn}/*",
    ]
  }
}

resource "aws_iam_role" "firehose" {
  name               = "tanach-study-firehose-datadog"
  assume_role_policy = data.aws_iam_policy_document.firehose_trust.json
}

resource "aws_iam_role_policy" "firehose" {
  name   = "backup-bucket"
  role   = aws_iam_role.firehose.id
  policy = data.aws_iam_policy_document.firehose.json
}

resource "aws_kinesis_firehose_delivery_stream" "datadog_cloudfront" {
  # Letters, digits, "_" and "-" only: CloudWatch log delivery rejects other names.
  name        = "tanach-study-cloudfront-to-datadog"
  destination = "http_endpoint"

  http_endpoint_configuration {
    name               = "Datadog"
    url                = var.datadog_firehose_url
    role_arn           = aws_iam_role.firehose.arn
    s3_backup_mode     = "FailedDataOnly"
    buffering_size     = 4 # MiB; Datadog's intake takes at most 4
    buffering_interval = 60
    retry_duration     = 60

    s3_configuration {
      role_arn           = aws_iam_role.firehose.arn
      bucket_arn         = aws_s3_bucket.firehose_backup.arn
      compression_format = "GZIP"
    }

    request_configuration {
      content_encoding = "GZIP"

      common_attributes {
        name  = "env"
        value = "prod"
      }

      common_attributes {
        name  = "service"
        value = "tanach-study-cloudfront"
      }
    }
  }

  # CloudFront's log delivery role may only write to streams carrying this tag.
  tags = {
    LogDeliveryEnabled = "true"
  }

  depends_on = [aws_iam_role_policy.firehose]

  lifecycle {
    ignore_changes = [http_endpoint_configuration[0].access_key]
  }
}

# Standard logging (v2): a delivery source (the distribution), a destination
# (the stream) and the delivery joining them. All in us-east-1, as CloudFront
# requires.
resource "aws_cloudwatch_log_delivery_source" "cloudfront" {
  name         = "tanach-study-cloudfront"
  log_type     = "ACCESS_LOGS"
  resource_arn = aws_cloudfront_distribution.staging.arn
}

resource "aws_cloudwatch_log_delivery_destination" "datadog" {
  name          = "tanach-study-datadog-firehose"
  output_format = "json"

  delivery_destination_configuration {
    destination_resource_arn = aws_kinesis_firehose_delivery_stream.datadog_cloudfront.arn
  }
}

resource "aws_cloudwatch_log_delivery" "cloudfront" {
  delivery_source_name     = aws_cloudwatch_log_delivery_source.cloudfront.name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.datadog.arn
}

# The CDN (cdn.tanachstudy.com: audio, images, static text) into the same stream
# and destination, with every field. Its lines reach Datadog with the same
# service; filter on @x-host-header:cdn.tanachstudy.com to tell them apart. Its
# legacy logging to the tanach-study-cdn-access-logs bucket (cdn.tf) carries on.
resource "aws_cloudwatch_log_delivery_source" "cdn" {
  name         = "tanach-study-cloudfront-cdn"
  log_type     = "ACCESS_LOGS"
  resource_arn = aws_cloudfront_distribution.cdn.arn
}

resource "aws_cloudwatch_log_delivery" "cdn" {
  delivery_source_name     = aws_cloudwatch_log_delivery_source.cdn.name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.datadog.arn
}
