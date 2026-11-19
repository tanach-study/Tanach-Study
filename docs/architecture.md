# Architecture

## Request path

```
browser -> CloudFront -> EC2 (Docker: gunicorn + Django, port 8080) -> RDS PostgreSQL
                                                      |
                                                      +-> S3 (admin uploads)

browser -> cdn.tanachstudy.com (S3 + CloudFront): audio and images
```

- **CloudFront** serves `www.`, `app.`, `lachish.` and `sorek.tanachstudy.com` from one
  distribution with a wildcard certificate (`*.tanachstudy.com`). It redirects
  HTTP to HTTPS, compresses responses (Brotli and gzip), and caches only what
  the application marks cacheable. Its origin is the server's Elastic IP on port
  8080, reachable from CloudFront only.
- **The server** (`tanach-study-app`, t3.micro) runs one container. Gunicorn
  serves Django; WhiteNoise serves the collected static files.
- **RDS** (PostgreSQL) holds the content: classes, teachers, schedules.
- **Media** (audio, images) lives in S3 and is served by `cdn.tanachstudy.com`.
  Pages link to it with absolute URLs (`CDN_BASE_URL`). The admin uploads
  recordings to `raw.tanachstudy.com`.

## Hostnames

`HOST` (comma-separated) lists every hostname Django accepts; it also sets the
allowed CSRF origins. `NOINDEX_HOSTS` lists the hostnames that get
`X-Robots-Tag: noindex`; `app.` is not among them. On every hostname `/`
serves the marketing home page.
CloudFront adds `CloudFront-Forwarded-Proto`, which Django trusts through
`SECURE_PROXY_SSL_HEADER`.

## Routes

| Path | Source |
|---|---|
| `/admin/` | Django admin |
| `/all` | JSON of all classes |
| `/feeds/rss/...`, `/feeds/atom/...`, `/feeds/podcast/...` | Feeds (`tssite/feeds/`) |
| `/schedules`, `/schedule/<id>` | Schedules |
| `/tanach-study/...`, `/parasha-study/...`, `/mishna-study/parts/`, `/mishna-study/masechet/...`, `/parasha-plus-study/...`, `/talmud-study/...`, `/yerushalmi/`, `/teachers/...` | Public pages (`web/`) |
| `/`, `/about/`, `/events/`, `/signup/`, `/donate/`, `/contact/`, `/map/`, and the program landing pages `/tanach-study/`, `/parasha-study/`, `/parasha-plus-study/`, `/mishna-study/`, `/tehillim-study/`, `/sefer-study/` | Marketing pages (`web/data/marketing/pages.json`) |
| `/emunah-study/...`, `/sefer-study-torah/...`, `/sefer-study-navi/...`, `/sefer-study-ketubim/...`, `/events/...` and a few unlinked draft pages | More marketing pages, kept at their Squarespace addresses |
| `/robots.txt` | Crawler file: allows everything, or disallows everything on `NOINDEX_HOSTS` hosts |
| `/manifest.webmanifest` | Web app manifest |

Public page URLs end in a slash; a request without one is redirected
(`APPEND_SLASH`).

## Public pages (`web/`)

- Pages are rendered on the server from the database (`web/catalog.py` groups
  and orders the classes) and from the JSON files in `web/data/` (the Tanach and
  Mishna text, part lists). There is no client-side data fetching; a small
  `site.js` handles the tabs, language selector, player and mobile navigation.
- Each page picks one of the program themes in `web/programs.py` (Tanach,
  Mishna, Parasha, Parasha Plus, Talmud); the default theme is Tanach.
- Teacher URLs are built by one function (`web/people.py`), used everywhere.
- The marketing pages (home, About, the program landings and so on) are entries in
  `web/data/marketing/pages.json`: a title and a list of content blocks, drawn by
  `web/templates/marketing/page.html` with its own stylesheet (`marketing.css`).
  Their images are on the CDN under `assets/marketing/`.

## Caching

Views are wrapped with `cache_control` helpers in `web/urls.py`:

| Kind | CloudFront (`s-maxage`) | Browser (`max-age`) | Setting |
|---|---|---|---|
| Pages built only from JSON files (`static_page`) | 30 minutes | 60 seconds | `STATIC_PAGE_CACHE_SECONDS` |
| Pages that read the database (`db_page`) | 5 minutes | 60 seconds | `PAGE_CACHE_SECONDS` |
| Admin, feeds, `/all`, errors | not cached | | |

The browser time is `BROWSER_CACHE_SECONDS`. After a deploy or a content
change, cached pages can lag by up to the times above.

## Configuration

Set in Parameter Store under `/tanach-study/prod/` (one SecureString each):

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | Django secret key |
| `HOST` | Allowed hostnames, comma-separated |
| `NOINDEX_HOSTS` | Hostnames that send `noindex` |
| `SECURE_PROXY_SSL_HEADER` | `HTTP_CLOUDFRONT_FORWARDED_PROTO` |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL connection |
| `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_CUSTOM_DOMAIN`, `AWS_REGION` | Where the admin stores uploads |

Optional: `DB_CONN_MAX_AGE` (default 60 seconds), `CDN_BASE_URL`,
`PAGE_CACHE_SECONDS`, `STATIC_PAGE_CACHE_SECONDS`,
`BROWSER_CACHE_SECONDS`, `DEBUG`. The server has no AWS access keys; it uses its
instance role.

## Known limitations

- After a recording is uploaded, the admin's transcoding step (Elastic
  Transcoder) does not work.
- Parasha Plus and Talmud masechet pages have no previous/next links.
- Teacher cards and pages show empty short-bio and "Sefarim taught" sections.
- On Parasha Study, the "Entire Parasha" text tab is empty, and a part that
  starts mid-chapter is shown from verse 1 of that chapter.
- `?part=` is ignored on Tanach pages.
- A single server handles all traffic. A deploy replaces the container, so
  requests that miss the CloudFront cache see a few seconds of 502s.
