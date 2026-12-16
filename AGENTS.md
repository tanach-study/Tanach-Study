# Notes for coding agents

Django application (Python 3.13, managed with uv) deployed as a Docker image to
one EC2 server behind CloudFront. Read [README.md](README.md) for the layout,
[docs/architecture.md](docs/architecture.md) for how requests, caching and
configuration work, and [infra/README.md](infra/README.md) for the AWS side.

## Before you push

Run what CI runs:

```
uv sync --all-extras --dev
uv run ruff check .
uv run ruff format --check .
CI=true SECRET_KEY=x uv run mypy .
uv run lint-imports
CI=true SECRET_KEY=x uv run python manage.py makemigrations --check --dry-run
node --test web/jstests/*.test.js
```

`CI=true` switches Django to SQLite. CI also builds the Docker image and
smoke-tests it, so keep `Dockerfile` and `.dockerignore` in step with new
top-level directories (the Dockerfile copies `manage.py`, `tsAdmin`, `tssite`
and `web` explicitly).

## Conventions

- Everything is typed: `mypy --strict` with `django-stubs` runs in CI and **`Any` is
  banned** (mypy `disallow_any_explicit`, ruff `ANN401`). Annotate every function.
  Files we read (`web/data/*.json`) are parsed by pydantic models in
  `web/schemas.py`, so a bad edit fails at load time; add a model there for any new
  file. Where a framework forces a type error, use a coded ignore
  (`# type: ignore[code]  # why`), never a bare one.
- Code is split into packages with one-way dependencies (see
  [docs/architecture.md](docs/architecture.md#modules)), enforced by `lint-imports`:
  `web` and the feeds sit on `tssite.schedules`, `tssite.library`, `tssite.people`
  and `tssite.core`. Another package's code is reached only through its `api.py`;
  to share something, export it there. Models are shared (one app, one migration
  history), but import them from the owning package's `api`, never from
  `tssite.models` (that is for Django and the migrations).
- Public page URLs end in a slash. Register new `web/` routes in `web/urls.py`
  wrapped in `static_page(...)` (JSON-only pages) or `db_page(...)` (pages that
  read the database); anything else must not be cached by CloudFront.
- Marketing pages (home, About, the program landings, Emunah Study and so on) are
  entries in `web/data/marketing/pages.json`: a title and a list of content blocks,
  drawn by `web/templates/marketing/page.html`, which also routes them. To add or
  change one, edit the JSON. Their images live on the CDN under
  `assets/marketing/`, never in the repo or the image.
- Settings come from environment variables (`tsAdmin/settings.py`); production
  values live in AWS Parameter Store under `/tanach-study/prod/`. Never commit
  secrets or AWS keys, and never put them in the image.
- Model changes need a migration (`makemigrations`); CI fails on a missing one.
  Deploy applies pending migrations before starting the new container, while the
  old one still serves, so write them to work with the previous version's code
  too (add in one deploy, remove in a later one). A rollback does not undo them.
- Media URLs are absolute (`CDN_BASE_URL`); don't serve audio from the app.

## Infrastructure

- Terraform in `infra/` runs only through the **Terraform** GitHub workflow
  (`plan`, then `apply`, both from `main`, run by hand). Don't run it locally and
  don't change Terraform-managed resources in the console.
- Deploys are automatic: when the **Server image** workflow succeeds on a push to
  `main`, the **Deploy** workflow deploys `latest`. Config changes in Parameter
  Store still need a manual **Deploy** run to take effect.
- A workflow that can assume an AWS role must never use `pull_request_target`, and
  must never run code or artifacts from a pull request or a fork. The one
  exception is the Terraform `plan` job, which plans the pull request's own
  Terraform on `pull_request` with the read-only `github-actions-terraform-plan`
  role (infra/github_plan.tf) and never for a fork; keep that role read-only and
  unable to read secrets. The Deploy workflow's `workflow_run` trigger only
  accepts a successful push build of `main`.
- Datadog secrets live under `/tanach-study/datadog/` in Parameter Store, never
  under `/tanach-study/prod/` (everything there becomes an app environment variable).
  Monitoring must never fail a deploy: `ensure_datadog_agent` in `tanach-deploy.sh`
  only warns. The image runs gunicorn under `ddtrace-run` with tracing off by
  default; only the deploy turns it on, and only while the Agent is running.
- Don't release or detach the server's Elastic IP; it is CloudFront's origin.
- Pin every `uses:` in `.github/workflows/` to a full commit SHA, with the tag in a
  comment (`uses: actions/checkout@<sha> # v6`). Dependabot keeps them current. The
  jobs that assume AWS roles must not run code or actions you have not pinned.

## Pull requests

Use a branch per change. Keep documentation (README, `docs/`, `infra/README.md`)
in step with the change.

`.github/CODEOWNERS` makes @joepin the owner of every path; the `main` ruleset
requires the code owner's approval, so only they can merge.

Every change must be validated with the `validate-changes` skill
(`.claude/skills/validate-changes/SKILL.md`): run Django locally, try the change
in a browser, and put screenshots of it working in the PR description.
