# CHART on AWS

Terraform for the AWS side of a CHART deployment: four private S3 buckets,
the permissions of the EC2 host that runs the compose stack, a nightly
database backup, the role GitHub Actions uses to publish the action feed,
and three account-wide guardrails. The host itself and the compose stack are
set up as described in [`../README.md`](../README.md).

| File           | Creates                                                                                          |
| -------------- | ------------------------------------------------------------------------------------------------ |
| `buckets.tf`   | Buckets for models, the action feed, the agent corpus and backups: private, versioned, encrypted |
| `host.tf`      | The host's IAM role and its S3 permissions; the 02:00 UTC backup run through SSM                 |
| `github.tf`    | The OIDC role the `publish-actions` workflow assumes, trusted for one repository and branch list |
| `account.tf`   | Account-level Block Public Access, EBS encryption by default, GuardDuty                          |
| `variables.tf` | Everything that differs between deployments                                                      |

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
- `make e2e-infra` from the repository root checks the result: anonymous
  reads are refused and credentialed reads succeed.

## Credentials for Terraform

Terraform's AWS SDK reads the usual credential sources. If you sign in with
`aws login`, export the session first:

```bash
eval "$(aws configure export-credentials --profile <profile> --format env)"
```
