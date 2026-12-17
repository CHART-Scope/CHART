# Deploys run through Systems Manager instead of SSH: the deploy workflow
# assumes a role with OIDC, drops the compose files in the backups bucket,
# and asks SSM to run the release script on the host. No key is stored in
# GitHub and no port is open for it.

data "aws_iam_policy_document" "github_deployer_trust" {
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
      values   = ["repo:${var.github_repository}:environment:${var.github_deploy_environment}"]
    }
  }
}

resource "aws_iam_role" "deployer" {
  name               = "chart-${var.environment}-deployer"
  description        = "GitHub deploy workflow: hand compose files to the host and run the release through SSM."
  assume_role_policy = data.aws_iam_policy_document.github_deployer_trust.json
}

data "aws_iam_policy_document" "deployer" {
  statement {
    sid       = "HandOffComposeFiles"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this["backups"].arn}/deploy/*"]
  }

  statement {
    sid       = "RunReleaseOnTheHost"
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ec2:${var.region}:${data.aws_caller_identity.current.account_id}:instance/${data.aws_instance.host.id}"]
  }

  statement {
    sid       = "RunShellScriptDocument"
    actions   = ["ssm:SendCommand"]
    resources = ["arn:aws:ssm:${var.region}::document/AWS-RunShellScript"]
  }

  statement {
    sid       = "ReadTheResult"
    actions   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "deployer" {
  name   = "deploy-through-ssm"
  role   = aws_iam_role.deployer.id
  policy = data.aws_iam_policy_document.deployer.json
}

# The runtime file for the compose stack, as one secret; the release script
# renders it on the host with the instance role. Its value is set from the
# host once (README), never from this configuration.
resource "aws_secretsmanager_secret" "runtime_env" {
  name        = "chart/${var.environment}/env"
  description = "CHART runtime environment file (.env.prod) for the compose stack"
}

data "aws_iam_policy_document" "host_runtime" {
  statement {
    sid       = "ReadComposeHandoff"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.this["backups"].arn}/deploy/*"]
  }

  statement {
    sid       = "ReadRuntimeEnv"
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:PutSecretValue"]
    resources = [aws_secretsmanager_secret.runtime_env.arn]
  }

  statement {
    sid       = "ReadOriginVerify"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.origin_verify.arn]
  }
}

resource "aws_iam_policy" "host_runtime" {
  name        = "chart-${var.environment}-host-runtime"
  description = "CHART host: read the deploy hand-off and the runtime environment secret."
  policy      = data.aws_iam_policy_document.host_runtime.json
}

resource "aws_iam_role_policy_attachment" "host_runtime" {
  role       = aws_iam_role.host.name
  policy_arn = aws_iam_policy.host_runtime.arn
}
