# The public edge: CloudFront with a web application firewall in front of
# the host. The internet reaches CloudFront; CloudFront reaches the host on
# its own origin name over TLS and proves itself with a header. The host's
# security group admits 443 only from CloudFront's address list once
# `restrict_origin_to_cloudfront` is on, and port 22 is never open.
#
# Cutover is two applies: the first builds the distribution, certificate
# and origin record while the public name still points at the host; the
# second (both switches on) moves the public name to CloudFront and closes
# the host to everyone else.

provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project     = "CHART"
      Environment = var.environment
      ManagedBy   = "terraform"
      Repository  = var.github_repository
    }
  }
}

# DNS is managed here only when the zone is in this account; otherwise the
# records to create are printed as outputs and made where the zone lives.
data "aws_route53_zone" "site" {
  count = var.manage_dns ? 1 : 0
  name  = var.domain_name
}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

locals {
  # With the zone in this account the origin gets a proper subdomain. Without
  # it, the host answers on an sslip.io name, which resolves to the embedded
  # address and gets a real certificate, so no DNS record is needed anywhere.
  origin_host = var.manage_dns ? "${var.origin_subdomain}.${var.domain_name}" : coalesce(
    var.origin_host_override,
    "${replace(data.aws_instance.host.public_ip, ".", "-")}.sslip.io",
  )
}

# The host, by name, so CloudFront has a stable TLS origin.
resource "aws_route53_record" "origin" {
  count   = var.manage_dns ? 1 : 0
  zone_id = data.aws_route53_zone.site[0].zone_id
  name    = local.origin_host
  type    = "A"
  ttl     = 300
  records = [data.aws_instance.host.public_ip]
}

# Certificate for the public name, in us-east-1 as CloudFront requires,
# validated through Route 53 automatically.
resource "aws_acm_certificate" "site" {
  count             = var.serve_through_cloudfront ? 1 : 0
  provider          = aws.us_east_1
  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_route53_record" "cert_validation" {
  for_each = var.manage_dns && var.serve_through_cloudfront ? {
    for option in aws_acm_certificate.site[0].domain_validation_options :
    option.domain_name => option
  } : {}
  zone_id         = data.aws_route53_zone.site[0].zone_id
  name            = each.value.resource_record_name
  type            = each.value.resource_record_type
  ttl             = 300
  records         = [each.value.resource_record_value]
  allow_overwrite = true
}

# Waits for the certificate to be issued: automatic when the zone is here,
# otherwise once the validation record from the outputs exists.
resource "aws_acm_certificate_validation" "site" {
  count           = var.serve_through_cloudfront ? 1 : 0
  provider        = aws.us_east_1
  certificate_arn = aws_acm_certificate.site[0].arn
  validation_record_fqdns = var.manage_dns ? [
    for r in aws_route53_record.cert_validation : r.fqdn
  ] : [for o in aws_acm_certificate.site[0].domain_validation_options : o.resource_record_name]
}

# Only CloudFront knows this value; Caddy refuses requests without it, so a
# request that somehow reaches the host directly is still turned away.
resource "random_password" "origin_verify" {
  length  = 40
  special = false
}

resource "aws_secretsmanager_secret" "origin_verify" {
  name        = "chart/${var.environment}/origin-verify"
  description = "Header value CloudFront sends to the host; Caddy requires it"
}

resource "aws_secretsmanager_secret_version" "origin_verify" {
  secret_id     = aws_secretsmanager_secret.origin_verify.id
  secret_string = random_password.origin_verify.result
}

# Managed rule groups block known attack patterns; the body-size rule is
# counted, not blocked, because VRA uploads are CSV files of up to 2 MB.
resource "aws_wafv2_web_acl" "edge" {
  provider = aws.us_east_1
  name     = "chart-${var.environment}-edge"
  scope    = "CLOUDFRONT"

  default_action {
    allow {}
  }

  rule {
    name     = "rate-limit-per-ip"
    priority = 1
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = 2000
        aggregate_key_type = "IP"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit-per-ip"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "aws-ip-reputation"
    priority = 2
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesAmazonIpReputationList"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-ip-reputation"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "aws-common"
    priority = 3
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
        rule_action_override {
          name = "SizeRestrictions_BODY"
          action_to_use {
            count {}
          }
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-common"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "aws-known-bad-inputs"
    priority = 4
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-known-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "chart-${var.environment}-edge"
    sampled_requests_enabled   = true
  }
}

# AWS managed cache and origin-request policies, by their fixed ids.
locals {
  cache_disabled  = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad" # CachingDisabled
  cache_optimized = "658327ea-f89d-4fab-a63d-7e88639e58f6" # CachingOptimized
  forward_all     = "216adef6-5c7f-47e4-b989-5492eafa07d3" # AllViewer
  # Until the public name points here, requests arrive on the *.cloudfront.net
  # name; the host must then see its own origin name as Host instead.
  forward_all_but_host = "b689b0a8-53d0-40ab-baf2-68738e2966ac" # AllViewerExceptHostHeader
  security_headers     = "67f7725c-6f97-4210-82d7-5512b31e9d03" # SecurityHeadersPolicy
}

resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  comment             = "CHART ${var.environment}"
  aliases             = var.serve_through_cloudfront ? [var.domain_name] : []
  price_class         = "PriceClass_All"
  http_version        = "http2and3"
  is_ipv6_enabled     = true
  web_acl_id          = aws_wafv2_web_acl.edge.arn
  default_root_object = ""

  origin {
    origin_id   = "host"
    domain_name = local.origin_host

    custom_origin_config {
      http_port                = 80
      https_port               = 443
      origin_protocol_policy   = "https-only"
      origin_ssl_protocols     = ["TLSv1.2"]
      origin_read_timeout      = 60
      origin_keepalive_timeout = 10
    }

    custom_header {
      name  = "X-Origin-Verify"
      value = random_password.origin_verify.result
    }
  }

  # Everything is dynamic by default: sign-in, API, dashboards.
  default_cache_behavior {
    target_origin_id           = "host"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.cache_disabled
    origin_request_policy_id   = var.serve_through_cloudfront ? local.forward_all : local.forward_all_but_host
    response_headers_policy_id = local.security_headers
  }

  # Hashed build assets and the explainer video are safe to cache at the edge.
  ordered_cache_behavior {
    path_pattern               = "/_next/static/*"
    target_origin_id           = "host"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = local.cache_optimized
    response_headers_policy_id = local.security_headers
  }

  ordered_cache_behavior {
    path_pattern               = "/model-media/*"
    target_origin_id           = "host"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = false
    cache_policy_id            = local.cache_optimized
    response_headers_policy_id = local.security_headers
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = var.serve_through_cloudfront ? null : true
    acm_certificate_arn            = var.serve_through_cloudfront ? aws_acm_certificate_validation.site[0].certificate_arn : null
    ssl_support_method             = var.serve_through_cloudfront ? "sni-only" : null
    minimum_protocol_version       = var.serve_through_cloudfront ? "TLSv1.2_2021" : "TLSv1"
  }
}

# The public name. Until `serve_through_cloudfront` is on it stays an A
# record to the host (adopted as-is); then it becomes an alias to CloudFront.
resource "aws_route53_record" "site_a" {
  count   = var.manage_dns ? 1 : 0
  zone_id = data.aws_route53_zone.site[0].zone_id
  name    = var.domain_name
  type    = "A"

  ttl     = var.serve_through_cloudfront ? null : 300
  records = var.serve_through_cloudfront ? null : [data.aws_instance.host.public_ip]

  dynamic "alias" {
    for_each = var.serve_through_cloudfront ? [1] : []
    content {
      name                   = aws_cloudfront_distribution.site.domain_name
      zone_id                = aws_cloudfront_distribution.site.hosted_zone_id
      evaluate_target_health = false
    }
  }
}

resource "aws_route53_record" "site_aaaa" {
  count   = var.manage_dns && var.serve_through_cloudfront ? 1 : 0
  zone_id = data.aws_route53_zone.site[0].zone_id
  name    = var.domain_name
  type    = "AAAA"

  alias {
    name                   = aws_cloudfront_distribution.site.domain_name
    zone_id                = aws_cloudfront_distribution.site.hosted_zone_id
    evaluate_target_health = false
  }
}

# The host's security group, adopted, with its rules declared inline so the
# first apply removes whatever else was open (SSH among it). 80 stays open to
# the world for the certificate challenge and the HTTPS redirect only; 443 is
# open to the world until the switch, then to CloudFront's address list.
data "aws_subnet" "host" {
  id = data.aws_instance.host.subnet_id
}

resource "aws_security_group" "host" {
  name   = var.host_security_group_name
  vpc_id = data.aws_subnet.host.vpc_id

  ingress {
    description = "ACME challenge and HTTPS redirect"
    protocol    = "tcp"
    from_port   = 80
    to_port     = 80
    cidr_blocks = ["0.0.0.0/0"]
  }

  dynamic "ingress" {
    for_each = var.restrict_origin_to_cloudfront ? [] : [1]
    content {
      description = "HTTPS, until CloudFront is in front"
      protocol    = "tcp"
      from_port   = 443
      to_port     = 443
      cidr_blocks = ["0.0.0.0/0"]
    }
  }

  dynamic "ingress" {
    for_each = var.restrict_origin_to_cloudfront ? [1] : []
    content {
      description     = "HTTPS from CloudFront only"
      protocol        = "tcp"
      from_port       = 443
      to_port         = 443
      prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
    }
  }

  egress {
    description = "Outbound"
    protocol    = "-1"
    from_port   = 0
    to_port     = 0
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    ignore_changes = [description, tags]
  }
}
