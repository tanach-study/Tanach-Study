# cdn.tanachstudy.com: the S3 bucket that holds the audio, images and static
# text, the CloudFront distribution in front of it, and its certificate. All
# three predate Terraform and were imported (applied 2026-12-06), so every value
# mirrors what was in the account at the time.
#
# This is the public face of the site's media: every piece of audio is served
# from here, so nothing in this file may be replaced. All three resources have
# prevent_destroy.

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

# Files stay public, listing does not. The bucket policy below grants only
# s3:GetObject, so anyone can fetch a file whose key they know; what let the
# public list every key (https://s3.amazonaws.com/cdn.tanachstudy.com/) was a
# public READ grant in the bucket's ACL. ignore_public_acls makes S3 disregard
# every public ACL grant on the bucket and its objects, so that grant stops
# working (and any future one is inert) while the policy keeps serving files.
# Uploads are unaffected: the admin writes with AWS_DEFAULT_ACL = None.
#
# The other three flags stay off on purpose: CloudFront reads the bucket
# unsigned (no origin access control), so the public policy must remain valid.
# Moving to an origin access control would let all four flags be on.
resource "aws_s3_bucket_public_access_block" "cdn" {
  bucket = aws_s3_bucket.cdn.id

  block_public_acls       = false
  ignore_public_acls      = true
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

# Adds Content-Disposition: attachment to a response whose request has ?dl=<name>,
# so the site's Download links save the file under a readable name. The code and
# why it is needed are in files/cdn_download.js; web/jstests/cdn-download.test.js
# tests it. It runs on every CDN response (viewer response, default behavior),
# returning all but ?dl ones unchanged.
resource "aws_cloudfront_function" "cdn_download" {
  name    = "tanach-study-cdn-download"
  runtime = "cloudfront-js-2.0"
  comment = "Content-Disposition: attachment for ?dl= links"
  publish = true
  code    = file("${path.module}/files/cdn_download.js")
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

    # ?dl=<name> makes a link download the file instead of opening it (the
    # Download links on the site). Every other response passes unchanged.
    function_association {
      event_type   = "viewer-response"
      function_arn = aws_cloudfront_function.cdn_download.arn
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
