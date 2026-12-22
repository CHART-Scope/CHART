# Weather API on AWS

Terraform for running Expert Analytics' downscaling API
(`expertanalytics/chart_weather`) in CHART's AWS account: a private S3 bucket
for its data, the ECS Express Mode service that runs it, and the permissions
of both. It has its own state, so it can't change the CHART host.

**A draft: nothing here has been applied.**

| File         | Creates                                                                                  |
| ------------ | ---------------------------------------------------------------------------------------- |
| `bucket.tf`  | The bucket: private, versioned, encrypted, old versions kept 30 days                     |
| `service.tf` | The service, its three roles and its log group                                           |
| `deploy.tf`  | What the existing `chart-weather-deployer` role needs to roll the service to a new image |

Things to know before applying:

- **The API is public.** Express Mode gives it an internet address and the API
  has no sign-in.
- **It costs money while it runs**: one task (1 vCPU, 3 GiB) is always on,
  behind a load balancer.
- **It needs the S3 support** in
  [chart_weather#193](https://github.com/expertanalytics/chart_weather/pull/193).
  An image without it ignores the bucket and serves no data.

## Before you start

- The setup in [`../terraform/README.md`](../terraform/README.md): a signed-in
  administrator session and the state bucket.
- The ECR repository `chart-weather`, with an image tagged `latest`, and the
  role `chart-weather-deployer`. The deploy workflow already uses both.
- The ECS cluster `default`. If `aws ecs describe-clusters --clusters default`
  doesn't show it as active, run `aws ecs create-cluster --cluster-name default`.

## Order

1. Create the bucket alone:

   ```bash
   cd infra/aws/weather-api
   terraform init -backend-config=environments/scope-sandbox.backend.hcl
   terraform plan -var-file=environments/scope-sandbox.tfvars \
     -target=aws_s3_bucket_policy.tls_only \
     -target=aws_s3_bucket_versioning.climate \
     -target=aws_s3_bucket_server_side_encryption_configuration.climate \
     -target=aws_s3_bucket_lifecycle_configuration.climate \
     -out=plan.tfplan
   terraform apply plan.tfplan
   ```

2. Copy Expert Analytics' two Azure containers, `climate-store` and
   `climate-static`, to prefixes of the same names. This needs read access to
   their storage account.
3. In `expertanalytics/chart_weather`, merge the S3 support, set the repository
   variable `AWS_CLIMATE_BUCKET` to the bucket's name, and update
   `aws-deploy`. That pushes an image that can read the bucket; with no
   service yet, the workflow stops there.
4. Plan and apply everything:

   ```bash
   terraform plan -var-file=environments/scope-sandbox.tfvars -out=plan.tfplan
   terraform apply plan.tfplan
   ```

5. Check `https://<endpoint>/api/v1/climate/dates?variable=temperature_2m`,
   with the address from `terraform output endpoints`. It should list periods.

After that, each push to `aws-deploy` rolls the service to a new image, and
Terraform leaves the image alone.

## Not covered

The daily job in `chart_weather` still writes only to Azure, so the copy goes
stale until a job writes to this bucket. That job and its role are the open
decision in
[Weather downscaling integration](../../../docs/weather-downscaling-integration.md).
