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
| `ec2.tf`, `iam_app.tf` | The app server `tanach-study-app` (t3.small, Ubuntu 24.04, 10 GB), its security group, its instance role, and the rule letting it reach RDS |
| `rds.tf` | The production database `studydata` (Postgres 18, db.t4g.micro, encrypted gp3, 20 GB) and the security group `TS-Data` (the unencrypted Postgres 16 original was replaced and deleted in December 2026; its final snapshot is `studydata-final`). All have `prevent_destroy`, and no password is in Terraform: `studydata`'s lives in Parameter Store, and its first one was an ephemeral write-only throwaway (see the comments in the file) |
| `edge.tf` | Elastic IP, the origin port (8080, open to CloudFront only), and the wildcard certificate `*.tanachstudy.com` |
| `cloudfront.tf` | The CloudFront distribution (Terraform name `staging`) serving `www.tanachstudy.com` |
| `cdn.tf` | `cdn.tanachstudy.com`, imported: the S3 bucket (files public by policy, public listing closed by ignoring public ACLs, no origin access control), the CloudFront distribution `ELTAW1I0NAYKJ` in front of it, and the `cdn.tanachstudy.com` certificate. All three have `prevent_destroy`. Also the CloudFront Function `tanach-study-cdn-download` (code in `files/cdn_download.js`), which makes `?dl=true` links download the file |
| `datadog.tf` | CloudFront access logs of both distributions (the site and the CDN) to Datadog: standard logging (v2), a Firehose stream, its role, and a bucket for failed deliveries |
| `dumps.tf` | The private bucket `dev.tanachstudy.com` for the daily content dump (`db-dumps/`), the app role's write-only policy on it, and the `tanach-study-dump-read` policy for people |
| `files/` | The boot script, `tanach-deploy` (deploys on the server; it also installs the dump timer and the Agent check, whose files are in `tssite/export_timer/` and `tssite/agent_checks/`, shipped in the app image) |

Not managed by Terraform: the other S3 buckets (only `cdn.tanachstudy.com`, the
Firehose backup bucket and the dump bucket are), DNS records, the Datadog account, and the hand-made pieces below.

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
  rollback). It copies the current `tanach-deploy.sh` to the server and runs it
  over SSM. It only trusts a successful push build of this repository's `main`.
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
  cache result, latency) of both distributions, the site and the CDN, to Datadog
  through one Firehose stream, with every field. Both arrive as
  `service:tanach-study-cloudfront`; the CDN's lines have
  `@x-host-header:cdn.tanachstudy.com`. Anything Datadog does not accept stays
  for two weeks in the `tanach-study-firehose-backup-*` bucket. The CDN also
  keeps its older logging to the `tanach-study-cdn-access-logs` bucket.
- **S3**: not monitored; S3 metrics exist only in CloudWatch.

Problems with the Agent never fail or roll back a Deploy: `tanach-deploy` prints
a warning and carries on.

The Agent also runs a small custom check for the content dump (below); `tanach-deploy`
copies it from the app image into `/etc/tanach-study/datadog/checks.d/` and mounts it,
with the dump's state directory read-only. An image without the check (a rollback to an
older one) just runs the Agent without it.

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

## Daily content dump

A dump of the site's **content** for testing, made once a day and kept for a week.

- **What**: `manage.py export_content --upload` writes a gzipped JSON fixture of the
  models listed in `CONTENT_MODELS` (`tssite/content_export.py`): the library, series,
  sponsors, teachers, recordings, teamim readings, schedules and pauses. Everything
  else is excluded and the reason is next to it in `EXCLUDED_MODELS`: auth users,
  groups and permissions, allauth accounts, emails and tokens, sessions, the admin
  log, content types, and what learners did (`UnitCompletion`, `RecordingPosition`,
  `LearningDay`). Tests fail if a new model is in neither list, or if a listed model
  has a user foreign key, an email field or a foreign key to an unlisted model.
- **Where**: the private bucket `dev.tanachstudy.com` (`dumps.tf`): all public access
  blocked, no website hosting (the dots are only a name), versioning off, AES256
  encryption, TLS only. Objects are `db-dumps/tanach-study-content-YYYY-MM-DD.json.gz`
  and `db-dumps/latest.json.gz` (rewritten each day). A lifecycle rule deletes objects
  under `db-dumps/` after 8 days, so about 7 daily dumps remain.
- **Who**: the app's instance role may `PutObject` under `db-dumps/` and list that
  prefix, nothing else (no read, no delete). Reading is the managed policy
  `tanach-study-dump-read` (output `dump_read_policy_arn`): attach it to your own IAM
  user or role. No access key is created by Terraform.
- **When**: `tssite/export_timer/` holds the three files that run it: the script
  `tanach-export-content`, `tanach-export-content.service` and
  `tanach-export-content.timer`. They ship in the app image, and on every Deploy
  `tanach-deploy` copies them out of the image, puts them in `/usr/local/bin` and
  `/etc/systemd/system` only if they changed, and enables the timer (idempotent; a
  failure only prints a warning). The timer runs daily at 10:17 UTC (2:17 or 3:17am
  Pacific): change the `OnCalendar=` line in the repository to move it. The script runs
  `docker exec tanach-study python manage.py export_content --upload` (15-minute
  timeout), once more after a minute if it fails. Logs: `journalctl -u
  tanach-export-content`. Run it now with `sudo systemctl start
  tanach-export-content.service` (or the `docker exec` line alone).
- **Monitoring**: every export records how it went in
  `/var/lib/tanach-study/export/state.json` on the server (mounted into the app container
  as `/var/lib/tanach-export`, `CONTENT_EXPORT_STATE_DIR`): status, time of the last
  success, duration, size. A custom Datadog Agent check
  (`tanach_content_export`, run every 60 s; the code is `tssite/agent_checks/`, shipped in the
  app image, which `tanach-deploy` copies out with `docker cp` into the Agent's `checks.d`)
  reads it, so no AWS access or secret is involved, and emits
  `tanach_study.content_export.age_seconds` (seconds since the last good dump),
  `.last_status` (1 success, 0 failure) and `.duration_seconds`, tagged `env:prod`,
  `service:tanach-study-app`. Until the first success the age counts from the `installed`
  marker the deploy creates, so a job that never runs also ages out. Because the metric
  is reported every minute, the monitor has dense data. Datadog is not managed by
  Terraform, so make the monitor by hand (Monitors > New > Metric, or the API) from this
  definition:

```json
{
  "name": "Content export: last good dump is over 26 hours old",
  "type": "query alert",
  "query": "max(last_10m):max:tanach_study.content_export.age_seconds{env:prod} > 93600",
  "message": "The daily content dump has not succeeded for over 26 hours (failed, or the timer never ran). Check `journalctl -u tanach-export-content` on the server.",
  "tags": ["service:tanach-study-app", "env:prod"],
  "options": {"thresholds": {"critical": 93600}, "notify_no_data": true, "no_data_timeframe": 30, "require_full_window": false}
}
```

  No data (a stopped Agent, or a server that is down) alerts after 30 minutes too. The
  state directory is world-writable (the app's user id belongs to the image); the server
  has no other users.
- **First run after merging**: apply Terraform (the bucket must exist first), run
  **Deploy** (installs the timer and restarts the Agent with the new check), then
  `sudo systemctl start tanach-export-content.service` and check `aws s3 ls
  s3://dev.tanachstudy.com/db-dumps/` and that `tanach_study.content_export.age_seconds` is near zero in Datadog.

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
