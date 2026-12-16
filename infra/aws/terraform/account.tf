# Account-wide settings. Each one closes a class of mistake for every
# resource in the account, not just CHART's.

resource "aws_s3_account_public_access_block" "all" {
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_ebs_encryption_by_default" "on" {
  enabled = true
}

resource "aws_guardduty_detector" "region" {
  enable                       = true
  finding_publishing_frequency = "SIX_HOURS"
}

resource "aws_guardduty_detector_feature" "s3_data_events" {
  detector_id = aws_guardduty_detector.region.id
  name        = "S3_DATA_EVENTS"
  status      = "ENABLED"
}
