# CHART on AWS

Terraform for the AWS side of a CHART deployment: four private S3 buckets,
the permissions of the EC2 host that runs the compose stack, a nightly
database backup, the role GitHub Actions uses to publish the action feed,
and three account-wide guardrails. The host itself and the compose stack are
set up as described in [`../README.md`](../README.md).

| File             | Creates                                                                                                         |
| ---------------- | --------------------------------------------------------------------------------------------------------------- |
| `buckets.tf`     | Buckets for models, the action feed, the agent corpus and backups: private, versioned, encrypted                |
| `host.tf`        | The host's IAM role and its S3 permissions; the 02:00 UTC backup run through SSM                                |
| `github.tf`      | The OIDC role the `publish-actions` workflow assumes, trusted for one repository and branch list                |
| `acquisition.tf` | The OIDC role the `acquire-climate` workflow assumes: read and write on the model bucket's `era5-cache/` prefix |
| `account.tf`     | Account-level Block Public Access, EBS encryption by default, GuardDuty                                         |
| `variables.tf`   | Everything that differs between deployments                                                                     |

## Before you start

- An AWS account and a signed-in CLI session with administrator access.
- An EC2 instance already running, with a `Name` tag and an instance role
  that has the SSM agent permissions (`AmazonSSMManagedInstanceCore`).
- An S3 bucket for Terraform state, created by hand once: private,
  versioned, encrypted.
- The GitHub OIDC identity provider in the account (IAM → Identity
  providers → `token.actions.githubusercontent.com`, audience
  `sts.amazonaws.com`). Only needed if you run the `publish-actions`
  workflow.

## Set up a deployment

1. Copy `environments/scope-sandbox.tfvars` to `environments/<name>.tfvars`
   and fill in your region, bucket names (bucket names are global, so pick
   your own), the host's `Name` tag and role, and your GitHub repository.
2. Copy `environments/scope-sandbox.backend.hcl` to
   `environments/<name>.backend.hcl` with your state bucket.
3. Run:

```bash
cd infra/aws/terraform
terraform init -backend-config=environments/<name>.backend.hcl
terraform plan -var-file=environments/<name>.tfvars -out=plan.tfplan
terraform apply plan.tfplan
```

Read the plan before applying. Buckets carry `prevent_destroy`, so a wrong
name fails the plan rather than replacing a bucket.

If the buckets or the host role already exist, add
[`import` blocks](https://developer.hashicorp.com/terraform/language/import)
for them before the first plan; Terraform then adopts them instead of
creating duplicates.

## After applying

- Point the compose deployment at the buckets: `MODEL_BUCKET`,
  `CHART_ACTIONS_URL` (`s3://<actions bucket>/v1/actions.json`) and
  `ERA5_MIRROR_URL` (`s3://<model bucket>/era5-cache`) in `.env.prod`, see
  [`../README.md`](../README.md).
- Set the output `actions_publisher_role_arn` as the repository variable
  `AWS_ACTIONS_PUBLISH_ROLE_ARN` so the feed workflow can sign in.
- Set `climate_acquirer_role_arn` as `AWS_CLIMATE_ACQUIRE_ROLE_ARN` and the
  model bucket name as `AWS_MODEL_BUCKET` so the daily acquisition workflow can
  fill the ERA5 mirror; it also needs the repository secret `CDSAPI_KEY`.
- `make e2e-infra` from the repository root checks the result: anonymous
  reads are refused and credentialed reads succeed.

## Credentials for Terraform

Terraform's AWS SDK reads the usual credential sources. If you sign in with
`aws login`, export the session first:

```bash
eval "$(aws configure export-credentials --profile <profile> --format env)"
```

## The edge and the deploy path (`edge.tf`, `deploy.tf`)

CloudFront with a web application firewall sits in front of the host, the
deploy runs through Systems Manager with an OIDC role instead of SSH, and
the runtime file lives in Secrets Manager. The cutover is two applies so the
site never stops answering:

1. **First apply**, with `serve_through_cloudfront` and
   `restrict_origin_to_cloudfront` both `false` (the defaults): adopts the
   host's security group and closes port 22, creates the origin record, the
   certificate (validated through Route 53), the firewall, the distribution,
   the deployer role and the secret. The public name still points at the
   host. Then:
   - write the runtime file into the secret
     (`aws secretsmanager put-secret-value --secret-id <runtime_env_secret> --secret-string file://.env.prod`),
     adding `ORIGIN_HOST=<origin_host>` and `ORIGIN_VERIFY=<origin_verify_header>`;
   - set the repository variables the deploy workflow reads
     (`AWS_DEPLOY_ROLE_ARN`, `AWS_APP_INSTANCE_ID`, `AWS_DEPLOY_BUCKET`,
     `AWS_RUNTIME_ENV_SECRET`, `PUBLIC_ORIGIN`) and delete the SSH secrets;
   - set the repository variables `ORIGIN_HOST` and `AWS_ORIGIN_VERIFY_SECRET`
     and deploy once, so Caddy holds a certificate for the origin name
     (`ORIGIN_VERIFY_ENFORCE` stays `false`: requiring the header before the
     public name points at CloudFront would lock everyone out);
   - check `https://<cloudfront_domain>/api/build` answers.
2. **Second apply**, with both switches `true` in the tfvars: the public name
   becomes an alias to CloudFront and the host admits HTTPS from CloudFront's
   address list only. Then set `ORIGIN_VERIFY_ENFORCE=true` and deploy once
   more, so the host also refuses requests without CloudFront's header. `make e2e-infra` with `CHART_ORIGIN_HOST=<origin_host>`
   proves the host refuses direct requests.

Port 80 stays open to everyone: it only answers the certificate challenge
and redirects to HTTPS.

### When the domain's zone is in another account

Set `manage_dns = false`. The origin then answers on the host's sslip.io name
(`<ip-with-dashes>.sslip.io`), which resolves without any record and gets a
real certificate, so CloudFront, the firewall and the header check are built
and tested on the distribution's own `*.cloudfront.net` name with no DNS
access at all. Finishing the cutover needs two records from whoever holds the
zone: the certificate validation CNAME and the apex alias to the distribution.
`terraform output dns_records_to_create` lists them once
`serve_through_cloudfront = true` is planned.
