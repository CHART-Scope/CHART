# The API on ECS Express Mode, which makes its own load balancer,
# certificate, security groups and scaling. The endpoint is public: the API
# has no sign-in of its own.

data "aws_ecr_repository" "api" {
  name = var.ecr_repository
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/chart/weather-api"
  retention_in_days = 30
}

data "aws_iam_policy_document" "tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs.amazonaws.com"]
    }
  }
}

# Pulls the image and writes the logs.
resource "aws_iam_role" "execution" {
  name               = "${var.service_name}-execution"
  assume_role_policy = data.aws_iam_policy_document.tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Lets ECS manage the load balancer and the rest.
resource "aws_iam_role" "infrastructure" {
  name               = "${var.service_name}-infrastructure"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "infrastructure" {
  role       = aws_iam_role.infrastructure.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSInfrastructureRoleforExpressGatewayServices"
}

# What the API itself may do: read its bucket. Without ListBucket S3 answers
# 403 instead of 404 for a chunk never written, and reads of such days fail.
resource "aws_iam_role" "task" {
  name               = "${var.service_name}-task"
  assume_role_policy = data.aws_iam_policy_document.tasks_assume.json
}

data "aws_iam_policy_document" "task" {
  statement {
    sid       = "ListClimateBucket"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.climate.arn]
  }

  statement {
    sid     = "ReadClimateData"
    actions = ["s3:GetObject"]
    resources = [
      "${aws_s3_bucket.climate.arn}/climate-store/*",
      "${aws_s3_bucket.climate.arn}/climate-static/*",
    ]
  }
}

resource "aws_iam_role_policy" "task" {
  name   = "read-climate-data"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

resource "aws_ecs_express_gateway_service" "api" {
  service_name            = var.service_name
  cluster                 = "default"
  execution_role_arn      = aws_iam_role.execution.arn
  infrastructure_role_arn = aws_iam_role.infrastructure.arn
  task_role_arn           = aws_iam_role.task.arn

  cpu               = tostring(var.cpu)
  memory            = tostring(var.memory)
  health_check_path = "/api/v1/health"

  scaling_target = [{
    auto_scaling_metric       = "AVERAGE_CPU"
    auto_scaling_target_value = 60
    min_task_count            = 1
    max_task_count            = var.max_tasks
  }]

  primary_container {
    image          = "${data.aws_ecr_repository.api.repository_url}:latest"
    container_port = 8000

    aws_logs_configuration = [{
      log_group         = aws_cloudwatch_log_group.api.name
      log_stream_prefix = "api"
    }]

    # The deploy workflow sends the same two, in this order.
    environment {
      name  = "CLIMATE_S3_BUCKET"
      value = aws_s3_bucket.climate.id
    }
    environment {
      name  = "AWS_REGION"
      value = var.region
    }
  }

  # Each deploy sets the image to a commit's; don't roll it back to latest.
  lifecycle {
    ignore_changes = [primary_container[0].image]
  }

  # Deleting the roles first leaves the service stuck draining.
  depends_on = [
    aws_iam_role_policy_attachment.execution,
    aws_iam_role_policy_attachment.infrastructure,
    aws_iam_role_policy.task,
  ]
}
