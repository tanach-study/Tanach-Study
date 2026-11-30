# Infrastructure

Terraform for the app server (us-east-1). It runs the Docker image that CI
builds, behind CloudFront. Terraform itself runs from GitHub Actions, so nobody
needs a terminal or an AWS login on their own machine.

## What Terraform manages

| File | What |
|---|---|
| `ecr.tf` | ECR repository `tanach-study-server` (commit tags immutable, `latest` can move, newest 10 images kept) |
| `github_oidc.tf` | `github-actions-image-push` role: CI on `main` may push images |
| `github_deploy.tf` | `github-actions-deploy` role: the Deploy workflow may run `tanach-deploy` on the server over SSM |
| `ec2.tf`, `iam_app.tf` | The app server `tanach-study-app` (t3.micro, Ubuntu 24.04, 10 GB), its security group, its instance role, and the rule letting it reach RDS |
| `edge.tf` | Elastic IP, the origin port (8080, open to CloudFront only), and the wildcard certificate `*.tanachstudy.com` |
| `cloudfront.tf` | The CloudFront distribution (Terraform name `staging`) serving `sorek.`, `app.` and `lachish.tanachstudy.com` |
| `files/` | The boot script and `tanach-deploy`, the script that deploys on the server |

Not managed by Terraform: the RDS database, the S3 buckets, DNS records, and
the hand-made pieces below.

## One-time setup (done by hand)

These had to exist before Terraform could run:

1. **State bucket** `tanachstudy-terraform-state` (S3, us-east-1, versioned,
   all public access blocked, default encryption). State can contain secrets.
2. **OIDC provider** for GitHub: URL `https://token.actions.githubusercontent.com`
   (no trailing slash), audience `sts.amazonaws.com`.
3. **Role `github-actions-terraform`** with `AdministratorAccess`, trusting that
   provider only for `repo:tanach-study/Tanach-Study:environment:production`
   and `refs/heads/main`. Both must hold: the workflow runs in the `production`
   environment from `main`. This role is not managed by Terraform, so renaming
   the default branch needs a hand edit of its trust policy in IAM. The
   Terraform workflow assumes it, so changing who can reach it is the most
   sensitive edit in the account.
4. **GitHub environment `production`** limited to the `main` branch. (Required
   reviewers need a paid plan, so there is no approval click.)

Never use the root user's keys for any of this.

## Workflows

- **Terraform** (`terraform.yml`): format and validate on pull requests that
  touch `infra/`. *Actions > Terraform > Run workflow* on `main` with `plan`
  (read it in the run summary), then again with `apply`.
- **Server image** (`server-image.yml`): builds and smoke-tests the image on
  pull requests that touch the Django app or the Dockerfile. On `main` it also pushes the commit tag
  and moves `latest` (only if the commit is still the head of `main`).
- **Deploy** (`deploy.yml`): *Actions > Deploy > Run workflow*. An empty tag
  deploys `latest`; a 12-character commit tag deploys that one (a rollback). It
  copies the current `tanach-deploy.sh` to the server and runs it over SSM.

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
- **Hostnames**: `sorek.`, `app.`, `lachish.` and `www.tanachstudy.com` all go through
  the one CloudFront distribution. Pages are cached as the application marks
  them (see [../docs/architecture.md](../docs/architecture.md)); the admin is
  never cached, and neither is `/accounts/` (sign-in and the account page): it has
  its own cache behavior that disables caching and still passes cookies to the
  application, so it holds even if a page there sends cache headers by mistake.
  The cache key includes the `Host` header, so each hostname has
  its own cached copy (pages name their own hostname in their canonical URLs).
  `HOST` in Parameter Store must list every hostname.
- **DNS** is at Squarespace. Each hostname is a CNAME to the
  `staging_cloudfront_domain` output (`*.cloudfront.net`): `app`, `lachish` and
  `sorek`. The wildcard certificate's validation CNAME (see the
  `wildcard_certificate_validation_records` output) must stay in place so ACM
  can renew it.
- **Adding a hostname**: add it to `additional_hostnames` in `variables.tf`
  (the wildcard certificate already covers any name under `tanachstudy.com`),
  add it to `HOST` in Parameter Store, merge and apply Terraform, run Deploy,
  then add its CNAME at Squarespace.
- **Elastic IP**: CloudFront's origin is the server's Elastic IP, so keep it
  attached; releasing it breaks the site.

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
6. Once `www.` is serving, add the site to Google Search Console. `app.`, `sorek.` and `lachish.` keep serving as they do today.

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
