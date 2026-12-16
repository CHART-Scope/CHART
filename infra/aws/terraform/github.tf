# GitHub Actions publishes the action feed by assuming this role with an
# OIDC token; no AWS key is stored in GitHub. Trust is limited to the named
# repository and branches.

data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "github_publisher_trust" {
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
      values   = [for b in var.github_branches : "repo:${var.github_repository}:ref:refs/heads/${b}"]
    }
  }
}

resource "aws_iam_role" "actions_publisher" {
  name               = "chart-actions-publisher"
  description        = "GitHub publish-actions workflow: writes ${var.actions_bucket}/v1/*"
  assume_role_policy = data.aws_iam_policy_document.github_publisher_trust.json
}

data "aws_iam_policy_document" "actions_publisher" {
  statement {
    sid       = "PublishFeed"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this["actions"].arn}/v1/*"]
  }
}

resource "aws_iam_role_policy" "actions_publisher" {
  name   = "publish-action-repository"
  role   = aws_iam_role.actions_publisher.id
  policy = data.aws_iam_policy_document.actions_publisher.json
}
