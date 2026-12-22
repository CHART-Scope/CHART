# Deploying CHART on AWS

CHART runs as a Docker Compose stack on one EC2 host behind Caddy, with
PostgreSQL/PostGIS on the host and model files, the action feed and climate
grids in private S3 buckets. Images come from GitHub Container Registry; the
host builds nothing. This page is what an operator needs to stand it up.
Scope's own sandbox, its GitHub deploy workflow and its secrets are
described in [docs/aws-sandbox.md](../../docs/aws-sandbox.md).

## What you need

- An EC2 instance (2 vCPU and 8 GB is enough for one country) running
  Ubuntu with Docker and the Compose plugin, the SSM agent (installed on
  Ubuntu AMIs), and an instance role.
- A domain pointing at the instance, with ports 80 and 443 open. Caddy
  obtains and renews the certificate.
- An SMTP account for sign-in codes ([sign-in](../../docs/sign-in.md)).
- A Copernicus CDS key for climate downloads.
- The AWS resources in [`terraform/`](terraform/README.md): buckets, the
  host role's permissions, the nightly backup. Apply that first.

## 1. The runtime file

Everything the stack needs is one file on the host,
`~/chart-deploy/aws/.env.prod`, mode 600. It is never in an image and never
in git. On AWS it lives in Secrets Manager (`chart/<environment>/env`, created
by `terraform/`) and the deploy renders it onto the host; write it there once:

```bash
aws secretsmanager put-secret-value --secret-id chart/<environment>/env --secret-string file://.env.prod
```

```dotenv
PUBLIC_ORIGIN=https://your-domain
POSTGRES_PASSWORD=a-long-random-password
KEYCLOAK_ADMIN_PASSWORD=a-long-random-password
CHART_BOOTSTRAP_TOKEN=a-long-random-token
MODEL_CONTROL_TOKEN=a-long-random-token
CHART_ADMIN_INITIAL_PASSWORD=a-long-random-first-password
CDSAPI_URL=https://cds.climate.copernicus.eu/api
CDSAPI_KEY=your-copernicus-key
SMTP_HOST=smtp.example.org
SMTP_USERNAME=your-smtp-username
SMTP_PASSWORD=your-smtp-password
SMTP_FROM=no-reply@your-domain
# Buckets from terraform/. Leave CHART_ACTIONS_URL empty to use the actions
# bundled with the image.
MODEL_BUCKET=your-model-bucket
CHART_ACTIONS_URL=s3://your-actions-bucket/v1/actions.json
ERA5_MIRROR_URL=s3://your-model-bucket/era5-cache
AWS_REGION=your-region
# With CloudFront in front (terraform/edge.tf): the origin name and the
# header value from `terraform output origin_verify_header`.
ORIGIN_HOST=origin.your-domain
ORIGIN_VERIFY=value-from-terraform-output
```

`KEYCLOAK_ADMIN_PASSWORD` is Keycloak's operator password. It has no default
on a server: the deploy stops when it is missing.

`CHART_ADMIN_INITIAL_PASSWORD` is the first password of the default `admin`
account, changed at first sign-in. Keep `POSTGRES_PASSWORD` URL-safe and do
not change it once a database volume exists.

## 2. Start the stack

Copy `docker-compose.yml` and `Caddyfile` from this folder next to the
runtime file, then:

```bash
cd ~/chart-deploy/aws
export IMAGE_PREFIX=ghcr.io/chart-scope/chart IMAGE_TAG=<release tag>
docker compose pull
docker compose up -d --remove-orphans
```

The first start prepares the databases, takes a backup, runs migrations,
syncs model files from the bucket, loads the Madhya Pradesh geography and
model release, configures Keycloak, and starts the web app, the API and
Caddy. `docker compose ps` shows the one-shot services as exited and the
long-running ones as healthy. Upgrading is the same two commands with a new
`IMAGE_TAG`; a database backup is taken before every migration.

Compose reads the buckets with the instance role. `MODEL_BUCKET_PUBLIC=1`
exists only for an installation that mirrors models from a public bucket.

## 3. Check it

```bash
curl -s https://your-domain/api/build
curl -s https://your-domain/chart-core/ready
```

Then sign in at `https://your-domain` as `admin` with the initial password.

## Operating it

- Deploys and operator access go through AWS Systems Manager; the host has
  no SSH port. A shell: `aws ssm start-session --target <instance id>`.
  Keycloak's admin console is not routed publicly; reach it with
  `aws ssm start-session --target <instance id> --document-name AWS-StartPortForwardingSession --parameters portNumber=8080,localPortNumber=8080`
  and open `http://localhost:8080/identity/admin/`.
- The runtime file is rendered from the Secrets Manager secret named in
  `terraform/` on every deploy; edit the secret, not the file, and redeploy.
- Logs: `docker logs --tail 100 chart-core` (or any service name).
- Backups: taken into `~/chart-deploy/aws/backups` before each migration
  and copied nightly to the backups bucket by the SSM association from
  `terraform/`; 35 days are kept there.
- Shell access: AWS Systems Manager Session Manager, which needs no open
  SSH port.
- Background work (predictions, climate pulls, forecasts) runs in the `chart-worker`
  container; `docker logs chart-worker` shows what it is doing.
- Named Docker volumes hold application data, model files, climate outputs
  and certificates; the host otherwise keeps only the three files above.

## Where things live

| Path on the host                        | What                                         |
| --------------------------------------- | -------------------------------------------- |
| `~/chart-deploy/aws/docker-compose.yml` | The stack                                    |
| `~/chart-deploy/aws/Caddyfile`          | Routes and TLS                               |
| `~/chart-deploy/aws/.env.prod`          | Your settings and secrets                    |
| `~/chart-deploy/aws/backups/`           | Database dumps before migrations             |
| Volume `chart-lbw-model` (`/models`)    | Model files and media synced from the bucket |
| Volume `chart-postgres-data`            | The database                                 |
