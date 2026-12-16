# The EC2 host: its role, what that role may do in S3, and the nightly
# database backup that SSM runs on it.

data "aws_instance" "host" {
  filter {
    name   = "tag:Name"
    values = [var.host_name_tag]
  }
  filter {
    name   = "instance-state-name"
    values = ["running"]
  }
}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "host" {
  name               = var.host_role_name
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "host_ssm" {
  role       = aws_iam_role.host.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "host_cloudwatch" {
  role       = aws_iam_role.host.name
  policy_arn = "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy"
}

# Read what the app serves; write only the ERA5 cache and its own backups.
data "aws_iam_policy_document" "host_s3" {
  statement {
    sid     = "ListAppBuckets"
    actions = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [
      aws_s3_bucket.this["models"].arn,
      aws_s3_bucket.this["actions"].arn,
      aws_s3_bucket.this["backups"].arn,
    ]
  }

  statement {
    sid     = "ReadModelsAndFeed"
    actions = ["s3:GetObject", "s3:GetObjectVersion"]
    resources = [
      "${aws_s3_bucket.this["models"].arn}/*",
      "${aws_s3_bucket.this["actions"].arn}/v1/*",
    ]
  }

  statement {
    sid       = "ReadWriteEra5Cache"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.this["models"].arn}/era5-cache/*"]
  }

  statement {
    sid     = "WriteBackups"
    actions = ["s3:PutObject"]
    resources = [
      "${aws_s3_bucket.this["backups"].arn}/postgres/*",
      "${aws_s3_bucket.this["backups"].arn}/ssm/*",
    ]
  }
}

resource "aws_iam_policy" "host_s3" {
  name        = "chart-host-s3"
  description = "CHART host: read models and feed, read-write the ERA5 cache, write backups."
  policy      = data.aws_iam_policy_document.host_s3.json
}

resource "aws_iam_role_policy_attachment" "host_s3" {
  role       = aws_iam_role.host.name
  policy_arn = aws_iam_policy.host_s3.arn
}

# 02:00 UTC daily: dump the database on the host and copy it to the backups
# bucket. Runs through SSM, so no cron on the box and no SSH.
resource "aws_ssm_association" "nightly_backup" {
  name             = "AWS-RunShellScript"
  association_name = "chart-nightly-db-backup"

  schedule_expression = "cron(0 2 * * ? *)"
  compliance_severity = "HIGH"
  max_concurrency     = "1"
  max_errors          = "0"

  targets {
    key    = "InstanceIds"
    values = [data.aws_instance.host.id]
  }

  parameters = {
    workingDirectory = var.deploy_dir
    executionTimeout = "1800"
    commands = join("\n", [
      "set -euo pipefail",
      "cd ${var.deploy_dir}",
      "set -a; . ./.env.prod; set +a",
      "export IMAGE_PREFIX=$${IMAGE_PREFIX:-ghcr.io/chart-scope/chart} IMAGE_TAG=$${IMAGE_TAG:-dev}",
      "docker compose run --rm --no-deps chart-backup",
      "aws s3 sync backups/ s3://${aws_s3_bucket.this["backups"].id}/postgres/ --exclude '*' --include 'chart-*.dump' --region ${var.region}",
    ])
  }

  output_location {
    s3_bucket_name = aws_s3_bucket.this["backups"].id
    s3_key_prefix  = "ssm/nightly-backup"
    s3_region      = var.region
  }
}
