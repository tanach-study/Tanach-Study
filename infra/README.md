# Infrastructure

Terraform for the app server (us-east-1). It runs the Docker image that CI
builds, behind CloudFront. Terraform itself runs from GitHub Actions, so nobody
needs a terminal or an AWS login on their own machine.

## What Terraform manages

| File | What |
|---|---|
| `ecr.tf` | ECR repository `tanach-study-server` (commit tags immutable, `latest` can move, newest 10 images kept) |
| `github_oidc.tf` | GitHub's OIDC provider (imported) and the `github-actions-image-push` role: CI on `main` may push images |
| `github_plan.tf` | `github-actions-terraform-plan` role: the plan on pull requests, read-only (no secrets, no writes) |
| `github_deploy.tf` | `github-actions-deploy` role: the Deploy workflow may run `tanach-deploy` on the server over SSM |
| `github_terraform.tf` | The `github-actions-terraform` role (AdministratorAccess) the Terraform workflow assumes, imported. It trusts the OIDC provider only for the `production` environment from `main`, and has `prevent_destroy` |
| `ec2.tf`, `iam_app.tf` | The app server `tanach-study-app` (t3.small, Ubuntu 24.04, 10 GB), its security group, its instance role, and the rule letting it reach RDS (plus, temporarily, `rds:ModifyDBInstance` on the database instances for the migration) |
| `rds.tf` | The production database `studydata` (Postgres 16, db.t3.micro, unencrypted, gp2) and its security group `TS-Data`, both imported, and `studydata-new`, its encrypted gp3 20 GB replacement (Postgres 18, db.t4g.micro) that the data is being moved into. All have `prevent_destroy`, and no password is in Terraform: `studydata`'s lives in Parameter Store, `studydata-new`'s first one is an ephemeral write-only throwaway (see the comments in the file) |
| `edge.tf` | Elastic IP, the origin port (8080, open to CloudFront only), and the wildcard certificate `*.tanachstudy.com` |
| `cloudfront.tf` | The CloudFront distribution (Terraform name `staging`) serving `www.tanachstudy.com` |
| `cdn.tf` | `cdn.tanachstudy.com`, imported: the S3 bucket (public read, no origin access control), the CloudFront distribution `ELTAW1I0NAYKJ` in front of it, and the `cdn.tanachstudy.com` certificate. All three have `prevent_destroy` |
| `datadog.tf` | CloudFront access logs to Datadog: standard logging (v2), a Firehose stream, its role, and a bucket for failed deliveries |
| `files/` | The boot script, `tanach-deploy` (deploys on the server) and `tanach-db-migrate` (the temporary database move, below) |

Not managed by Terraform: the other S3 buckets (only `cdn.tanachstudy.com` and the
Firehose backup bucket are), DNS records, the Datadog account, and the hand-made pieces below.

**Imported resources.** Things that predate Terraform are brought in with an
`import` block (`import { to = ..., id = ... }`) next to the resource's
configuration. The pull request plan shows each as "will be imported", and the
configuration must match the account closely enough that the plan shows no other
change (apart from the `Project` and `ManagedBy` tags). Fix the configuration, not
the resource, when it does not. After the apply has recorded the resource in
state, delete its `import` block.

## One-time setup (done by hand)

These had to exist before Terraform could run:

1. **State bucket** `tanachstudy-terraform-state` (S3, us-east-1, versioned,
   all public access blocked, default encryption). State can contain secrets.
2. **OIDC provider** for GitHub: URL `https://token.actions.githubusercontent.com`
   (no trailing slash), audience `sts.amazonaws.com`. Now in Terraform
   (`github_oidc.tf`).
3. **Role `github-actions-terraform`** with `AdministratorAccess`, trusting that
   provider only for `repo:tanach-study/Tanach-Study:environment:production`
   and `refs/heads/main`. Both must hold: the workflow runs in the `production`
   environment from `main`. Now in Terraform (`github_terraform.tf`), with
   `prevent_destroy`. Renaming the default branch means editing its trust policy
   there, and that edit changes the role the workflow itself runs as: the apply
   that changes it is the last one the old trust policy allows, so get it right.
   Changing who can reach it is the most sensitive edit in the account.
4. **GitHub environment `production`** limited to the `main` branch, with the
   maintainer as required reviewer. A Terraform plan or apply waits for their
   approval before it can assume the role, so a collaborator with Write access
   cannot run one on their own.

Never use the root user's keys for any of this.

## Workflows

- **Terraform** (`terraform.yml`): format, validate and a read-only plan on pull
  requests that touch `infra/` (the plan is in the run summary; it uses the
  `github-actions-terraform-plan` role and does not wait for approval). The real
  plan and apply are by hand: *Actions > Terraform > Run workflow* on `main` with
  `plan` (read it in the run summary), then again with `apply`.
- **Server image** (`server-image.yml`): builds and smoke-tests the image on
  pull requests that touch the Django app or the Dockerfile. On `main` it also pushes the commit tag
  and moves `latest` (only if the commit is still the head of `main`).
- **Deploy** (`deploy.yml`): runs by itself when Server image succeeds on a push
  to `main` and deploys `latest`. By hand (*Actions > Deploy > Run workflow*) an
  empty tag deploys `latest`; a 12-character commit tag deploys that one (a
  rollback). It copies the current `tanach-deploy.sh` (and `tanach-db-migrate.sh`) to the server and runs it
  over SSM. It only trusts a successful push build of this repository's `main`.
- **Database migration** (temporary): `infra/files/tanach-db-migrate.sh`, which
  every Deploy installs on the server as `tanach-db-migrate` (so run a Deploy
  after it changes). By hand in Session Manager: `sudo tanach-db-migrate check`
  is read only; `copy` rehearses the move to `studydata-new` (repeatable, the app
  keeps serving from the old database); `cutover yes` stops the app, copies once
  more, renames `studydata` to `studydata-old` and `studydata-new` to `studydata`
  (so `DB_HOST` does not change), restarts the app and checks it, and puts the
  names back if anything fails. Start a cutover detached so a dropped session
  can't interrupt it: `sudo systemd-run --unit=tanach-db-migrate --collect
  /usr/local/bin/tanach-db-migrate cutover yes`, then `sudo journalctl -fu
  tanach-db-migrate`. Afterwards Terraform's state no longer matches the
  instances until the follow-up change repoints it: don't run a Terraform apply
  in between. The server role has `rds:ModifyDBInstance` on the three instances
  only for this; remove it with the script when the old database is deleted.

## The server

- **Configuration** lives in Parameter Store under `/tanach-study/prod/`, one
  SecureString per variable: `SECRET_KEY`, `HOST`, `NOINDEX_HOSTS`,
  `SECURE_PROXY_SSL_HEADER`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`,
  `DB_PASSWORD`, `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_CUSTOM_DOMAIN`, `AWS_REGION`.
  The last part of each name becomes the variable name, so no quotes in values.
  Changes take effect at the next Deploy.
- **Shell access**: EC2 console > the instance > Connect > Session Manager (no
  SSH, no open port 22). Useful: `sudo docker logs --tail 50 tanach-study`,
  `free -m`, `df -h /`, and `/var/log/tanach-study-init.log` for the first boot.
- **Deploying by hand**: `sudo tanach-deploy <tag>`. It pulls the image, rebuilds
  the environment from Parameter Store, applies database migrations (a one-off
  `manage.py migrate` in the new image; if it fails the deploy stops and the
  running container is left alone), replaces the container (published on port
  8080), checks `/mishna-study/parts/` answers, and rolls back if it doesn't.
  The old container keeps serving during the migration, so a migration must work
  with the previous version's code too, and a rollback does not undo migrations.
- **Hostnames**: `www.tanachstudy.com` is the only hostname. It goes through
  the one CloudFront distribution (`app.`, `lachish.` and `sorek.` were retired in
  December 2026). Pages are cached as the application marks
  them (see [../docs/architecture.md](../docs/architecture.md)); the admin is
  never cached, and neither is `/accounts/` (sign-in and the account page): it has
  its own cache behavior that disables caching and still passes cookies to the
  application, so it holds even if a page there sends cache headers by mistake.
  The cache key includes the `Host` header, so each hostname has
  its own cached copy (pages name their own hostname in their canonical URLs).
  `HOST` in Parameter Store must list every hostname (today only
  `www.tanachstudy.com`).
- **DNS** is at Squarespace (the name servers are the `ns-cloud-*.googledomains.com`
  ones Squarespace Domains uses). `www` is a CNAME to the
  `staging_cloudfront_domain` output (`*.cloudfront.net`). The bare
  `tanachstudy.com` points at the Squarespace site, and its MX and SPF records
  are Google Workspace; leave them alone. The wildcard certificate's validation
  CNAME (see the `wildcard_certificate_validation_records` output) must stay in
  place so ACM can renew it.
- **Adding a hostname**: add it to `hostnames` in `variables.tf`
  (the wildcard certificate already covers any name under `tanachstudy.com`),
  add it to `HOST` in Parameter Store, merge and apply Terraform, run Deploy,
  then add its CNAME at Squarespace. A hostname for testing should also go in
  `NOINDEX_HOSTS`.
- **Removing a hostname**: delete its CNAME at Squarespace first, wait out the
  record's TTL (the records were 4 hours), then remove it from `hostnames`, merge
  and apply Terraform, take it out of `HOST` in Parameter Store and run Deploy.
  Doing it in this order means nobody is sent to CloudFront for a name it no
  longer accepts.
- **Elastic IP**: CloudFront's origin is the server's Elastic IP, so keep it
  attached; releasing it breaks the site.

## Monitoring (Datadog)

Datadog (site `datadoghq.com`, US1) watches the server, the database and
CloudFront, without the AWS CloudWatch integration (so no CloudWatch API polling
charges):

- **The server and its containers**: the Datadog Agent runs as a container beside
  the app, started by `tanach-deploy` on every Deploy (image `gcr.io/datadoghq/agent:7`,
  memory-capped by `DD_MEMORY` in the script). It reports CPU, memory, disk and
  Docker metrics, tagged `env:prod`. The Agent adds no `service` tag of its own, so
  the app's `service:tanach-study-app` (on its logs, traces and container) is the
  only one. The app and the Agent share a Docker network (`tanach-net`), so the app
  finds the Agent by name and the Agent's port is not published on the host.
- **Logs**: the Agent collects the app container's output (gunicorn's access and
  error logs) and tags it `service:tanach-study-app`, the same service name the
  traces use, so logs and traces link up in Datadog. Each line of a Python traceback
  arrives as its own log entry.
- **APM (traces)**: the image runs gunicorn under `ddtrace-run`. Tracing is off by
  default (`DD_TRACE_ENABLED=false` in the Dockerfile, so CI and local runs are
  unchanged) and `tanach-deploy` turns it on for the app container only while the
  Agent is running. If the Agent is down the site keeps serving and the tracer
  logs a failed-to-send warning.
- **RDS (PostgreSQL)**: the Agent's Postgres check connects as a read-only
  `datadog` user. This gives database-level metrics (connections, transactions,
  locks, cache hit rate), not RDS instance metrics (CPU, free storage, IOPS),
  which exist only in CloudWatch.
- **CloudFront**: `datadog.tf` sends every access-log line (host, path, status,
  cache result, latency) to Datadog through Firehose. Anything Datadog does not
  accept stays for two weeks in the `tanach-study-firehose-backup-*` bucket.
- **S3**: not monitored; S3 metrics exist only in CloudWatch.

Problems with the Agent never fail or roll back a Deploy: `tanach-deploy` prints
a warning and carries on.

### Secrets and hand-made pieces

None of the keys are in the repository. They live in Parameter Store under
`/tanach-study/datadog/`, **not** under `/tanach-study/prod/`, because everything
under `prod/` becomes an environment variable of the app container.

| Parameter (SecureString) | Used by |
|---|---|
| `DD_API_KEY` | The server (the Agent, at every Deploy) and the Firehose stream, which gets it by hand (below), never through Terraform. Without it no Agent starts and the app runs untraced |
| `DD_POSTGRES_PASSWORD` | The server, for the Postgres check. Without it the Agent runs but skips that check |

The `datadog` database user is made by hand, not by Terraform: a member of
`pg_monitor` that can read `pg_stat_database`, with the password above.

Terraform does not manage the Firehose stream's `access_key` (it ignores it), so
the key never enters the Terraform state. Set it on the stream yourself, from a
shell with AWS access, after the stream is first created and whenever you rotate
the key:

```
KEY=$(aws ssm get-parameter --name /tanach-study/datadog/DD_API_KEY \
  --with-decryption --query Parameter.Value --output text)
S=tanach-study-cloudfront-to-datadog
read -r VID DID < <(aws firehose describe-delivery-stream --delivery-stream-name $S \
  --query 'DeliveryStreamDescription.[VersionId,Destinations[0].DestinationId]' --output text)
aws firehose update-destination --delivery-stream-name $S \
  --current-delivery-stream-version-id "$VID" --destination-id "$DID" \
  --http-endpoint-destination-update "{\"EndpointConfiguration\":{\"Url\":\"https://aws-kinesis-http-intake.logs.datadoghq.com/v1/input\",\"Name\":\"Datadog\",\"AccessKey\":\"$KEY\"}}"
```

(Use the same URL as `datadog_firehose_url`.) Until the key is set, Firehose
cannot deliver and logs pile up in the backup bucket for two weeks. To rotate a
key, change the parameter, run the commands above (Firehose) and Deploy (Agent).

## Moving www.tanachstudy.com from Squarespace to this site

`www.` is the site's canonical hostname (see
[../docs/squarespace-migration-plan.md](../docs/squarespace-migration-plan.md)).
It is in `additional_hostnames`, so CloudFront already accepts it; nothing
reaches it until the DNS record changes. The wildcard certificate covers it. The
bare `tanachstudy.com` is out of scope and stays where it is.

1. Merge and apply Terraform (it adds the `www.` alias to the distribution).
2. In Parameter Store add `www.tanachstudy.com` to `HOST`, and run **Deploy**.
   Check `https://sorek.tanachstudy.com/` shows the marketing home page and the
   marketing pages look right, with all their images (they are on the CDN under
   `assets/marketing/`).
3. A day ahead, lower the TTL of the `www` record at Squarespace.
4. Cut over: in Squarespace's DNS settings, change the `www` record to a CNAME
   to the `staging_cloudfront_domain` output (`*.cloudfront.net`). Change no
   other record. Keep the Squarespace site live until you have checked
   `https://www.tanachstudy.com/` and `/robots.txt`.
5. **Rollback**: point `www` back at Squarespace's value.
6. Once `www.` is serving, add the site to Google Search Console. (`app.`, `sorek.` and `lachish.`, which served the app during the migration, have since been retired.)

## Security headers

A CloudFront response headers policy (`tanach-study-security`) adds
`Strict-Transport-Security` and `Permissions-Policy` to every response on every
hostname. HSTS starts at a day (`hsts_max_age_seconds`): browsers remember it for
that long, so a broken certificate would lock visitors out for that long. Once
every hostname has served HTTPS correctly for a while, raise it to a year
(`31536000`) in `variables.tf` and apply. It deliberately has no `includeSubDomains`
or `preload`, because the bare `tanachstudy.com` is served by Squarespace.

## Changing infrastructure

Edit `.tf` files in a pull request, merge, then run the Terraform workflow
(`plan`, read it, `apply`). Don't change Terraform-managed resources in the
console; the next plan will want to undo it.
