# The weather API's data, with the same keys as Expert Analytics' Azure
# containers: climate-store/ holds the daily ERA5-Land store and
# climate-static/ the static layers. Private, like the buckets in
# ../terraform/buckets.tf.

resource "aws_s3_bucket" "climate" {
  bucket = var.climate_bucket

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "climate" {
  bucket = aws_s3_bucket.climate.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "climate" {
  bucket = aws_s3_bucket.climate.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "climate" {
  bucket = aws_s3_bucket.climate.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

data "aws_iam_policy_document" "tls_only" {
  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.climate.arn, "${aws_s3_bucket.climate.arn}/*"]
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "tls_only" {
  bucket = aws_s3_bucket.climate.id
  policy = data.aws_iam_policy_document.tls_only.json

  depends_on = [aws_s3_bucket_public_access_block.climate]
}

# Each daily write replaces chunks of the store, so old versions add up.
resource "aws_s3_bucket_lifecycle_configuration" "climate" {
  bucket = aws_s3_bucket.climate.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.climate]
}
