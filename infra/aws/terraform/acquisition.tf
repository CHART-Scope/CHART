# The scheduled acquisition workflow (acquire-climate) fills the ERA5 mirror
# in the model bucket from GitHub Actions with an OIDC token: it may only
# read and write the era5-cache prefix. Same trust as the feed publisher.

resource "aws_iam_role" "climate_acquirer" {
  name               = "chart-climate-acquirer"
  description        = "GitHub acquire-climate workflow: fills ${var.model_bucket}/era5-cache/*"
  assume_role_policy = data.aws_iam_policy_document.github_publisher_trust.json
}

data "aws_iam_policy_document" "climate_acquirer" {
  statement {
    sid       = "FillTheEra5Mirror"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.this["models"].arn}/era5-cache/*"]
  }
}

resource "aws_iam_role_policy" "climate_acquirer" {
  name   = "fill-era5-mirror"
  role   = aws_iam_role.climate_acquirer.id
  policy = data.aws_iam_policy_document.climate_acquirer.json
}
