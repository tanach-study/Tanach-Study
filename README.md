# Tanach Study

The Django application behind Tanach Study: the marketing pages, the public study
pages, the admin, the `/all` JSON endpoint and the RSS/Atom/podcast feeds. It runs as a Docker
container on EC2 behind CloudFront.

| Hostname | What it serves |
|---|---|
| `www.tanachstudy.com` | The whole site: the marketing pages, the study pages, the admin, the feeds and `/all`. It is the hostname search engines index and the only one this application serves |
| `cdn.tanachstudy.com` | Audio, images and static text (S3 + CloudFront, not part of this repo) |

## Layout

| Path | What |
|---|---|
| `manage.py`, `tsAdmin/` | Django project: settings, URLs, WSGI |
| `tssite/` | Everything but the pages: the Django app (one app, one migration history) split into packages — `core`, `people`, `library`, `media`, `catalog`, `schedules` — plus the admin, `/all` and the feeds. See [docs/architecture.md](docs/architecture.md#modules) |
| `web/` | The public pages: views, templates, static files and the data layer. The marketing pages' content is `web/data/marketing/pages.json`, drawn by `web/templates/marketing/` |
| `web/data/` | JSON files the pages render (marketing pages, part lists); `web/schemas.py` holds the typed models that parse them. The Tanach and Mishna text is in `tssite/library/data/` |
| `Dockerfile`, `.dockerignore` | The production image |
| `infra/` | Terraform for the server, CloudFront and CI roles (see [infra/README.md](infra/README.md)) |
| `.github/workflows/` | CI, image build, deploy and Terraform workflows |
| `scripts/` | Helper scripts (`install-system-deps.sh`); not part of the image |
| `docs/` | Architecture notes (see [docs/architecture.md](docs/architecture.md)) and the long-lived design specs in `docs/design/` (data model, typing and module boundaries: [docs/design/data-model-and-boundaries.md](docs/design/data-model-and-boundaries.md); a reviewable copy is the artifact <https://claude.ai/artifact/QzN6Buo15p3YY9WggEvxTF>) |

## Running locally

Requires [uv](https://docs.astral.sh/uv/) and `libpq` headers (for `psycopg2`);
`scripts/install-system-deps.sh` installs the headers on Debian and Ubuntu.

```
uv sync
CI=true SECRET_KEY=dev DEBUG=1 HOST=localhost uv run python manage.py migrate
CI=true SECRET_KEY=dev DEBUG=1 HOST=localhost uv run python manage.py runserver
```

Sign in with Google is off unless `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are
set; see [Accounts](docs/architecture.md#accounts).

`CI=true` makes Django use a local SQLite file (`db.sqlite3`) instead of
PostgreSQL. The public pages read the database, so most pages need data; load
it from a database dump or point `DB_*` at a PostgreSQL database instead. With no
dump, `uv run python manage.py seed_demo_data` (DEBUG or CI only) fills an empty
database with a sample recording for every Nevi'im and Ketuvim perek; run the
server with `AWS_STORAGE_BUCKET_NAME=dev AWS_S3_CUSTOM_DOMAIN=cdn.tanachstudy.com`
so audio URLs can be built (no AWS access is used).

To try the See it pictures locally, import a picture set into a folder that stands
in for the CDN, switch the panel on, and open the staff preview
(`/admin/see-it/shofetim/6/`; make a staff user with `manage.py createsuperuser`):

```
export LOCAL_CDN_ROOT=$HOME/local-cdn SEE_IT_ENABLED=1   # with DEBUG=1 and CI=true as above
uv run python manage.py import_see_it path/to/see-it-shoftim.json
uv run python manage.py runserver
```

Checks that CI runs on every push:

```
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
```

## Deploying

1. Merge to `main`. The **Server image** workflow builds the image, smoke-tests
   it and pushes it to ECR as `latest` (and under the 12-character commit tag).
2. When that workflow succeeds, the **Deploy** workflow runs by itself and
   deploys `latest`. It applies any pending database migrations before it starts
   the new container; if a migration fails, the running container is left alone.
   Merges that change only docs or `infra/` build no image, so they do not deploy.
3. To deploy by hand (a Parameter Store change, or a rollback), run **Actions >
   Deploy > Run workflow**. An empty tag deploys `latest`; a commit tag deploys
   that image.

Configuration lives in AWS Parameter Store, not in the repository. Infrastructure
changes go through the **Terraform** workflow. Details are in
[infra/README.md](infra/README.md).
