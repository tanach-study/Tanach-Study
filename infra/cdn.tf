# cdn.tanachstudy.com: the S3 bucket that holds the audio, images and static
# text, the CloudFront distribution in front of it, and its certificate. All
# three predate Terraform and are brought in by the `import` blocks below, so
# every value mirrors what was in the account at the time. A plan must show no
# change to them apart from the Project/ManagedBy tags. Once the import has been
# applied, delete the `import` blocks.
#
# This is the public face of the site's media: every piece of audio is served
# from here, so nothing in this file may be replaced. All three resources have
# prevent_destroy.

import {
  to = aws_s3_bucket.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_s3_bucket_server_side_encryption_configuration.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_s3_bucket_public_access_block.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_s3_bucket_policy.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_s3_bucket_cors_configuration.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_s3_bucket_website_configuration.cdn
  id = "cdn.tanachstudy.com"
}

import {
  to = aws_acm_certificate.cdn
  id = "arn:aws:acm:us-east-1:396299985109:certificate/0229aae4-7297-4b50-a5ee-9fdbb38c917d"
}

import {
  to = aws_cloudfront_distribution.cdn
  id = "ELTAW1I0NAYKJ"
}

resource "aws_s3_bucket" "cdn" {
  bucket = "cdn.tanachstudy.com"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  rule {
    bucket_key_enabled       = false
    blocked_encryption_types = ["SSE-C"]

    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Nothing is blocked: the bucket is read directly by CloudFront's S3 origin,
# which is not signed (no origin access control), so it must be publicly
# readable. Moving to an origin access control would let all four flags be on.
resource "aws_s3_bucket_public_access_block" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  block_public_acls       = false
  ignore_public_acls      = false
  block_public_policy     = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_policy" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "PublicReadGetObject"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.cdn.arn}/*"
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.cdn]
}

resource "aws_s3_bucket_cors_configuration" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  cors_rule {
    allowed_headers = ["Authorization", "Content-Length", "Cache-Control"]
    allowed_methods = ["GET"]
    allowed_origins = ["*"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_website_configuration" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  index_document {
    suffix = "index.html"
  }

  error_document {
    key = "error.html"
  }
}

# validation_method is left out on purpose: it is not known how this older
# certificate was validated (DNS or email), changing it would replace the
# certificate, and Terraform keeps whatever the account has.
resource "aws_acm_certificate" "cdn" {
  domain_name = "cdn.tanachstudy.com"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_cloudfront_distribution" "cdn" {
  enabled         = true
  is_ipv6_enabled = true
  http_version    = "http2"
  price_class     = "PriceClass_100"
  aliases         = ["cdn.tanachstudy.com"]

  default_root_object = "index.html"

  origin {
    origin_id   = "S3-cdn.tanachstudy.com"
    domain_name = "cdn.tanachstudy.com.s3.amazonaws.com"

    # The S3 REST endpoint with no origin access identity and no origin access
    # control: CloudFront reads the bucket as the public. (No s3_origin_config
    # block: with an empty identity the provider records none.)
    connection_attempts = 3
    connection_timeout  = 10
  }

  logging_config {
    bucket          = "tanach-study-cdn-access-logs.s3.amazonaws.com"
    prefix          = "cdn-logs/"
    include_cookies = false
  }

  default_cache_behavior {
    target_origin_id       = "S3-cdn.tanachstudy.com"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD", "OPTIONS"]
    compress               = true
    min_ttl                = 0
    default_ttl            = 86400
    max_ttl                = 31536000

    forwarded_values {
      query_string = false
      headers      = ["Origin"]

      cookies {
        forward = "none"
      }
    }
  }

  ordered_cache_behavior {
    path_pattern           = "/assets/tanach"
    target_origin_id       = "S3-cdn.tanachstudy.com"
    viewer_protocol_policy = "allow-all"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = false
    min_ttl                = 86400
    default_ttl            = 2629743
    max_ttl                = 31536000

    forwarded_values {
      query_string = false

      cookies {
        forward = "none"
      }
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate.cdn.arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.1_2016"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}
