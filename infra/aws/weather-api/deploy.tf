# The deploy workflow's role and the image repository were made by hand and
# stay so: this only adds what rolling the service needs. The role's trust
# (the aws-deploy branch of expertanalytics/chart_weather) isn't touched.

data "aws_iam_role" "deployer" {
  name = var.deployer_role_name
}

data "aws_iam_policy_document" "deployer" {
  statement {
    sid = "RollTheService"
    actions = [
      "ecs:DescribeExpressGatewayService",
      "ecs:DescribeServices",
      "ecs:UpdateExpressGatewayService",
    ]
    resources = [aws_ecs_express_gateway_service.api.service_arn]
  }

  # Each update registers a task definition; AWS also lists the gateway
  # actions as needed for UpdateExpressGatewayService.
  statement {
    sid = "RegisterTaskDefinition"
    actions = [
      "ecs:AssociateGatewayWithCluster",
      "ecs:CreateGateway",
      "ecs:RegisterTaskDefinition",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "TagWhatItRegisters"
    actions   = ["ecs:TagResource"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "ecs:CreateAction"
      values   = ["CreateGateway", "RegisterTaskDefinition"]
    }
  }

  statement {
    sid     = "PassTheServiceRoles"
    actions = ["iam:PassRole"]
    resources = [
      aws_iam_role.execution.arn,
      aws_iam_role.infrastructure.arn,
      aws_iam_role.task.arn,
    ]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ecs.amazonaws.com", "ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "deployer" {
  name   = "roll-express-service"
  role   = data.aws_iam_role.deployer.name
  policy = data.aws_iam_policy_document.deployer.json
}
