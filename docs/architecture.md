# Architecture

## Request path

```
browser -> CloudFront -> EC2 (Docker: gunicorn + Django, port 8080) -> RDS PostgreSQL
                                                      |
                                                      +-> S3 (admin uploads)

browser -> cdn.tanachstudy.com (S3 + CloudFront): audio and images
```

- **CloudFront** serves `www.tanachstudy.com` from one
  distribution with a wildcard certificate (`*.tanachstudy.com`). It redirects
  HTTP to HTTPS, compresses responses (Brotli and gzip), and caches only what
  the application marks cacheable. Its origin is the server's Elastic IP on port
  8080, reachable from CloudFront only.
- **The server** (`tanach-study-app`, t3.small) runs one container. Gunicorn
  serves Django; WhiteNoise serves the collected static files.
- **RDS** (PostgreSQL) holds the content: classes, teachers, schedules.
- **Media** (audio, images) lives in S3 and is served by `cdn.tanachstudy.com`.
  Pages link to it with absolute URLs (`CDN_BASE_URL`). The admin uploads
  recordings to `raw.tanachstudy.com`.

## Hostnames

`HOST` (comma-separated) lists every hostname Django accepts; it also sets the
allowed CSRF origins. `NOINDEX_HOSTS` lists the hostnames that get
`X-Robots-Tag: noindex`; it is empty in production, because `www.` is the only
hostname and it is indexed (set it if you add a hostname for testing). On every
hostname `/` serves the marketing home page.
CloudFront adds `CloudFront-Forwarded-Proto`, which Django trusts through
`SECURE_PROXY_SSL_HEADER`.

## Response headers

Following the [OWASP HTTP Headers Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html):

| Header | Set by | Value |
|---|---|---|
| `Server` | `gunicorn.conf.py` | `webserver` (gunicorn would say `gunicorn`); CloudFront cannot hide its own `via` and `x-amz-cf-*` headers |
| `Strict-Transport-Security` | CloudFront response headers policy (`infra/cloudfront.tf`) | `max-age=var.hsts_max_age_seconds`, no `includeSubDomains` or `preload` |
| `Permissions-Policy` | the same policy | `camera=(), microphone=(), geolocation=()` |
| `Content-Security-Policy` | `ContentSecurityPolicyMiddleware`, from `settings.CONTENT_SECURITY_POLICY` | `frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self' https://accounts.google.com` (Chrome checks `form-action` against the redirect that follows a form post, and "Continue with Google" redirects to Google) |
| `Content-Security-Policy-Report-Only` | the same middleware | the full allowlist (scripts, styles, fonts, images, media and frames by host). It blocks nothing; violations show in the browser console. Add a new third-party host here first, and move directives into the enforced policy once pages are clean. |
| `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Cross-Origin-Opener-Policy` | Django | `DENY`, `nosniff`, `strict-origin-when-cross-origin`, `same-origin` |

Session and CSRF cookies are `Secure` (not under `DEBUG=1`, which is plain HTTP)
and `HttpOnly`. `cdn.tanachstudy.com` (S3) is not managed by this repository's
Terraform and sends no security headers.

## Routes

| Path | Source |
|---|---|
| `/admin/` | Django admin |
| `/all` | JSON of all classes |
| `/feeds/rss/...`, `/feeds/atom/...`, `/feeds/podcast/...` | Feeds (`tssite/feeds/`) |
| `/schedules/`, `/schedules/<id>/` | Schedules: a list, and a page for each with today's perek, a calendar and list, and its pauses (`web/views/schedules.py`). `/schedule/<id>` and `/schedules` redirect here |
| `/tanach-study/...`, `/parasha-study/...`, `/mishna-study/parts/`, `/mishna-study/masechet/...`, `/parasha-plus-study/...`, `/talmud-study/...`, `/yerushalmi/`, `/teachers/...` | Public pages (`web/`) |
| `/`, `/about/`, `/events/`, `/signup/`, `/donate/`, `/contact/`, `/map/`, `/privacy/` (privacy policy) and `/terms/` (terms of use), and the program landing pages `/tanach-study/`, `/parasha-study/`, `/parasha-plus-study/`, `/mishna-study/`, `/tehillim-study/`, `/sefer-study/` | Marketing pages (`web/data/marketing/pages.json`) |
| `/emunah-study/...`, `/sefer-study-torah/...`, `/sefer-study-navi/...`, `/sefer-study-ketubim/...`, `/events/...` and a few unlinked draft pages | More marketing pages, kept at their Squarespace addresses |
| `/accounts/...` | Sign in with Google, the account page and the learner's own pages and endpoints (see [Accounts](#accounts)); off until configured |
| `/credits/images/` | Image credits: author, licence and source of every picture shown in See it (`web/views/images.py`); a 404 until `SEE_IT_ENABLED` |
| `/admin/see-it/<sefer>/<perek>/` | Staff-only preview of a perek with its pending pictures (`web/views/tanach.py` `perek_preview`); never cached |
| `/robots.txt` | Crawler file: allows everything, the same on every host |
| `/manifest.webmanifest` | Web app manifest |

Public page URLs end in a slash; a request without one is redirected
(`APPEND_SLASH`).

### Podcast feeds

| Feed | Program | Recordings |
|---|---|---|
| `/feeds/podcast/tanach-study` | Tanach Study | Nach (`tssite/feeds/nach.py`) |
| `/feeds/podcast/mishna-study` | Mishna Study | corpus `mishna` |
| `/feeds/podcast/parasha-study` | Parasha Study | corpus `torah` |
| `/feeds/podcast/parasha-plus-study` | Parasha Study Plus | corpus `parasha` |

The last three (`tssite/feeds/podcast.py`) list every dated recording that has audio,
newest first, with no item limit. Each item's GUID is `urn:tanachstudy:<program>:<recording id>`
(not a permalink), so it never changes for a recording. The audio is the CDN file and the
enclosure length is the file's size in bytes (`Recording.audio_bytes`, stored by
`manage.py check_media`; 0 for a recording not checked yet). A recording whose file
the check found gone is left out of the three feeds. The `itunes:owner` email is
`info@tanachstudy.com` for all three (Apple Podcasts Connect uses it to verify the owner). Like all feeds they are not cached by CloudFront.

### Media status: players that cannot play

Every audio player asks `Lesson.audio_state` (`tssite/media/status.py: audio_state`):

| State | When | The page shows |
|---|---|---|
| `ready` | an audio address exists and the last check did not find it gone | the player |
| `missing` | no uploaded file and no `audio_url` (a series that was never recorded) | "Not yet recorded" |
| `restoring` | `media_status = "broken"` | "This recording is being restored" |

"Not yet recorded" is derived from the address, so it can never go stale.
`Recording.media_status` (`unchecked`, `ok`, `broken`), `media_checked_at` and
`audio_bytes` (and `TeamimReading.media_status`) are written only by
`manage.py check_media` and the admin; the migration (0041) adds them with
`db_default`, so the previous release's code can still insert rows.

`manage.py check_media` sends a `HEAD` for every recording's audio and every teamim
reading (a one-byte ranged `GET` if the server refuses `HEAD`), at most `--rate`
requests a second (default 5) across `--workers` threads (default 4). A 404, a 410
or an empty file marks the recording broken; a file that loads is marked ok again
(so a re-upload heals the page at the next run) and its `Content-Length` is stored
for the podcast feeds. A timeout, a 5xx or a 403 changes nothing. `--dry-run`
writes nothing, `--recheck-broken` looks only at the broken ones, `--corpus` and
`--limit` narrow it, `--format csv` prints the problems as CSV, and the exit code is
1 when anything is broken. It does not check videos. It is the writing counterpart of the read-only `check_media_links` report (see [Checking media links](#checking-media-links-week-2-spec-12), which also checks videos and the parts pages): use that to list problems, this to hide the dead players. Run it from a shell on the
server (a cron or a scheduled task later); it never writes to the CDN.

`manage.py seed_known_broken` marks the 162 addresses the December 2026 audit found
returning 404 (`tssite/media/data/known_broken.json`) so the pages are right before
the first crawl; it touches only recordings never checked, so a crawl always wins.
In the admin, Recordings can be filtered by status and bulk-marked ok or broken, and
uploading a new file resets the status to `unchecked`.

Listings that were not already skipping test classes (`/all`, `/feeds/rss/all`) leave out
the empty placeholder rows (`catalog.without_placeholders`: teacher "Testing" and no
audio, audio address or video). The pages always did. A marketing video that is gone
from YouTube is marked `"unavailable": true` in `pages.json` and shows a notice.

## Schedules and holidays

`Schedule.get_classes` skips Shabbat, yom tov, Purim and Tisha B'Av. The holiday
dates are in `tssite/data/skip_days.json` (2020 to 2036), read once per process by
`tssite/holidays.py`; asking `hdate` per day took about 10 ms each and made a
long-running schedule take seconds. Dates outside the file fall back to `hdate`.
A test fails a year before the file runs out: raise `LAST_YEAR` in
`tssite/holidays.py`, run `manage.py generate_skip_days`, and commit the result.

## Public pages (`web/`)

- The schedule pages are cached like the other database pages. Schedules belong
  to nobody yet, so every visitor sees the same page. The "Add a pause" and "New
  schedule" forms are only shown: their submit buttons are disabled until login
  exists. Once schedules are per user, serve these pages uncached (do not wrap
  them in `db_page`).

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
| Admin (including the See it staff preview), feeds, `/all`, `/accounts/`, errors | not cached | | |

The browser time is `BROWSER_CACHE_SECONDS`. After a deploy or a content
change, cached pages can lag by up to the times above.

## Monitoring

Datadog (US1) receives its data without going through CloudWatch. The Datadog
Agent, a container beside the app on the server, reports host and Docker metrics,
runs the Postgres check against RDS, collects the app's container logs, and
receives traces from the app (gunicorn runs under `ddtrace-run`; tracing is on
only while the Agent is up). CloudFront's access logs reach Datadog through a
Firehose stream (`infra/datadog.tf`). Secrets are in Parameter
Store under `/tanach-study/datadog/`, separate from the app's `prod/` parameters.
See [../infra/README.md](../infra/README.md#monitoring-datadog) for the details.

## Configuration

Set in Parameter Store under `/tanach-study/prod/` (one SecureString each):

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | Django secret key |
| `HOST` | Allowed hostnames, comma-separated |
| `NOINDEX_HOSTS` | Hostnames that send `noindex` |
| `SECURE_PROXY_SSL_HEADER` | `HTTP_CLOUDFRONT_FORWARDED_PROTO` |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | PostgreSQL connection |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth client; sign-in is off until both are set |
| `ACCOUNTS_HOST` | The one hostname that serves `/accounts/`, e.g. `www.tanachstudy.com` |
| `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_CUSTOM_DOMAIN`, `AWS_REGION` | Where the admin stores uploads |

Optional: `PLACES_MAP_ENABLED` and `FAMILY_CHARTS_ENABLED` (the perek map and the family charts, spec 44), `PICTURE_SUGGESTIONS_ENABLED` (the suggestion and AI-picture staff commands, spec 43) and `THREE_D_ENABLED` (spec 45), `SEE_IT_ENABLED` (the public See it panel and the credits page; off until decision D-2), `LOCAL_CDN_ROOT` (development only: a folder that stands in for the CDN bucket for pictures), `DB_CONN_MAX_AGE` (default 60 seconds), `CDN_BASE_URL`,
`PAGE_CACHE_SECONDS`, `STATIC_PAGE_CACHE_SECONDS`,
`BROWSER_CACHE_SECONDS`, `DEBUG`. The server has no AWS access keys; it uses its
instance role.

## Accounts

Visitors can sign in with Google to get an account page (name, email and profile
picture). It is [django-allauth](https://docs.allauth.org/) with the Google
provider only: no passwords, no local sign-up, no other providers. `/admin/`
keeps its own username and password login.

- **Off until configured.** Without `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`
  every `/accounts/` URL is a 404 and the menu has no "Sign In" link. The tables
  (`account_*`, `socialaccount_*`) exist either way, so the schema never differs
  between environments.
- **One hostname.** `web.middleware.AccountsMiddleware` redirects `/accounts/` on
  every hostname but `ACCOUNTS_HOST` to that one. It is the only redirect URI
  registered with Google, and the session cookie stays on it. Set it in
  production.
- **Never cached.** Every `/accounts/` response is `no-store, private` and
  `noindex`. The public pages are cached and shared by CloudFront, so they must be
  the same for everyone: the menu shows the same "Sign In" link to all visitors
  (`/accounts/login/` forwards a signed-in visitor to their account page), and no
  public template may read `request.user`. `web/test_accounts.py` checks that a
  signed-in visitor gets the same public pages, with no `Set-Cookie` and no
  `Vary: Cookie`.
- **Accounts are keyed by Google's user id** (`sub`), never by email: a visitor
  whose email changed at Google keeps their account, and a Google account is never
  merged into another account because the email matches. Email addresses are not
  required to be unique (`ACCOUNT_UNIQUE_EMAIL = False`), so a Google user whose
  email matches a staff account made in `/admin/` gets a separate account. Revisit
  this before sending email to users.
- **Only the profile is stored**: name, email and the picture's URL (the image is
  loaded from `lh3.googleusercontent.com` with `referrerpolicy="no-referrer"`).
  Google's tokens are not stored.
- The templates are in `web/templates/account/`, `socialaccount/`, `accounts/` and
  `allauth/layouts/`; the last makes any allauth page we did not override use the
  site layout.

### The learner's own pages and data

Everything personal (where a learner stopped, what they learned, their schedule
and reminder) lives under `/accounts/`, so it inherits the rules above: CloudFront
never caches it and every response is `no-store, private`. The routes are in
`web/private_urls.py` (included from `tsAdmin/urls.py` before allauth's), and none
is wrapped in `static_page` or `db_page`.

- The data is in `tssite.progress` (`RecordingPosition`, `UnitCompletion`,
  `LearningDay`, `LearnerSettings`) and in `Schedule.owner`. Every row is deleted
  with its user (all `CASCADE`); `/accounts/delete/` deletes an account and
  everything stored about the learner. Staff accounts cannot delete themselves
  there.
- Public pages stay identical for everyone. Their scripts ask for anything
  personal through `web/static/web/js/private.js`, which calls the JSON endpoints
  and resolves to `null` when nobody is signed in (401) or sign-in is off (404).
  The CSRF cookie is HttpOnly, so `GET /accounts/whoami/` hands the token to
  scripts, which send it as `X-CSRFToken`.
- JSON endpoints answer 401 (not a redirect to the login page) for visitors
  (`web.views.private.json_login_required`); bodies are parsed by pydantic models.
- Dates a learner's activity counts toward are their own: the browser sends its
  local date, believed only within a day of UTC (`web.views.private.local_day`).
- A script-readable `ts_signed_in=1` cookie is set (and cleared) by
  `AccountsMiddleware`, on `/accounts/` responses only. It holds nothing secret;
  `private.js` makes no request at all without it, so anonymous visitors to the
  cached study pages never reach the origin for personal data.

#### Resume and mark learned

Every study page's player carries `data-recording-id`, and
`web/static/web/js/progress.js` (loaded by `web/base.html`) does the rest for a
signed-in learner:

| Endpoint | What it does |
|---|---|
| `GET /accounts/progress/?recordings=1,2` | Where they stopped in each (`position`, `duration`, `resumable`) and how many times they learned its perek (`times`, `last`). |
| `POST /accounts/progress/position/` | `{recording, position, duration, listened, day}`, sent every 15 s while playing, on pause and on `pagehide` (`keepalive`). `listened` is wall-clock seconds played since the last save, capped at 120 per save, and adds to `LearningDay.listened_seconds`. |
| `POST /accounts/progress/learned/` | `{recording, day}`: one more `UnitCompletion` for the recording's unit (learning a perek again counts again). |
| `POST /accounts/progress/learned/undo/` | Deletes the learner's latest completion of that unit. |

"Resume at 14:32" is offered between 10 s from the start and 10 s from the end
(`tssite.progress.services`). "Learned" belongs to the unit, so every part and
series of a perek shares one count. The "Mark learned" pill is on the Tanach
perek page, hidden in the HTML and shown by the script.

#### A learner's own schedule

`/accounts/schedule/new/` lets a learner pick a track and a start date;
`/accounts/schedule/` shows their schedule, its finish date and the coming days.

- A personal schedule is a `Schedule` with an `owner`. `Schedule.objects.public()`
  (no owner) is what `/schedules/`, `/schedules/<id>/` and the schedule feed
  show; a learner's own is a 404 there. One schedule per learner is `active`;
  starting another archives the last.
- Tracks are in `tssite/schedules/tracks.py`: `nach`, `neviim`, `ketuvim`,
  `tehillim` and `sefer:<slug>`. The key is stored on `Schedule.track`, so
  never rename one. Their steps come from `catalog.track_units`: one step per
  perek (every part of its first series), introductions and test classes left
  out. The public schedules still walk every recording (`schedule_lessons`).
- The days are the public schedules' days. `tssite.schedules.plan.learning_dates`
  is the walk `Schedule.get_classes` always made (a test checks it against the
  old loop), so no class on Shabbat, yom tov (as kept in the diaspora), Purim
  or Tisha B'Av, or during a pause. `schedule_day(schedule, date)` says what is on
  a day: perakim to learn, a rest day (with its name, in English and Hebrew, and
  the next learning day), not started yet, or finished. `per_day` is 1 or 2.
- "Today" is the learner's own: the browser's IANA time zone is saved on the
  schedule and on `LearnerSettings` when the schedule is made, and
  `plan.local_today(zone, now)` gives the date there (UTC for an unknown zone).

#### Today

`/accounts/today/` is where a learner lands after signing in
(`LOGIN_REDIRECT_URL`, and `/accounts/` redirects there). It reads the active
schedule's `schedule_day` for the learner's own date and shows:

- today's perek (or two), each with its recordings' players right on the page
  (`progress.js` offers to resume and saves the place) and a "Mark learned" pill;
- on Shabbat, yom tov or a pause, a rest-day card with the next perek and its
  day; before the start, when it begins; after the end, "Mazal tov";
- "Continue …": the recording the learner most recently stopped partway through
  (`progress.latest_unfinished`), unless it is one of today's;
- "Catch up": perakim from the last two weeks of the schedule not marked learned.

The Hebrew date comes from `hdate` (`schedules.hebrew_date`). Tests set the
page's clock with `mock.patch("web.views.today._now")`.

#### Streaks and My learning

`/accounts/me/` shows the streak, the best streak, perakim learned, hours
listened, this week (Sunday to Shabbat) and a map of every perek of Nach.

- A day counts when the learner listened for a minute (`LearningDay.COUNTS_AFTER_SECONDS`)
  or marked a perek learned. The streak (`tssite.progress.streaks.compute_streak`,
  a pure function) is the run of counted days up to today. Shabbat, the
  holidays the schedules skip and the learner's schedule pauses are rest days:
  they never break it, and learning on one still counts. Today not done yet
  keeps yesterday's streak alive. The streak shows on Today as a chip.
- Totals come from `learning_summary`: distinct perakim marked learned (the
  map), every completion (repeats included), listened seconds and counted days.

### The installable app (PWA)

`web/views/pwa.py` serves the manifest (`/manifest.webmanifest`, a
`static_page`), the service worker (`/sw.js`, `no-cache` and
`Service-Worker-Allowed: /`, never a `static_page`) and `/offline/`. Both base
templates link the manifest and load `web/static/web/js/pwa.js`, which
registers the worker; the learner's pages also offer "Add to home screen"
(Chrome's install prompt, or a how-to line on iPhone Safari), once.

- The installed app opens on `/accounts/today/?source=pwa` when sign-in is on
  (`/` otherwise) and runs standalone.
- The worker stores the static files and `/offline/` when it installs, keeps a
  copy of up to 60 public pages a visitor opened (only responses marked
  `public`, never `private`, `no-store` or `Vary: Cookie`), and falls back to
  `/offline/`. It never handles `/accounts/`, `/admin/`, `/feeds/`, `/all/`,
  `/api/`, non-GET requests, Range (audio) requests or other origins.
- Its cache names carry `worker_version()`, a hash of the worker and the files
  it stores, so changing either installs a new worker and drops the old caches.
  Add a file to `PRECACHE_STATIC` to have it stored.

### Daily email reminders

A learner turns the email on and picks a time at `/accounts/reminders/` (linked
from Today and the account page). `manage.py send_daily_reminders` sends the
ones due; it is meant to run every 15 minutes (`--dry-run` lists who would get
one). The logic is `tssite.reminders.daily.send_due_reminders`:

- Due: reminders on, active account with an email Google verified
  (`REMINDERS_REQUIRE_VERIFIED_EMAIL`, on by default), at or up to
  `REMINDER_WINDOW_HOURS` (3) after their time in their time zone, not sent
  today (`LearnerSettings.last_reminder_on`), and their active schedule has a
  perek today. No email on Shabbat, yom tov, a pause, before the start or after
  the end. On the day before Shabbat or yom tov a later time is moved to
  `REMINDER_EREV_LATEST_HOUR` (12:00).
- Once a day: the day is claimed with a conditional update before sending, so
  overlapping runs cannot both send; a failed send releases the claim and the
  next run retries.
- The message (`compose.py`, templates in `tssite/templates/reminders/`) has a
  text and an HTML part, a "Listen now" link to Today, and `List-Unsubscribe` +
  `List-Unsubscribe-Post` (RFC 8058 one-click, which Gmail and Yahoo require).
  `/accounts/reminders/unsubscribe/<token>/` asks on GET (mail scanners open
  links) and turns the email off on POST without a CSRF token (the one-click
  POST comes from the mail provider).
- Sending: `REMINDER_SENDER=django` uses `EMAIL_BACKEND` (console by default;
  tests use locmem); `REMINDER_SENDER=ses` uses Amazon SES v2 with the
  instance role (a raw MIME message, so the headers survive).

Nothing is sent until `REMINDERS_ENABLED=true`. Before turning it on: verify
the sending domain in SES with DKIM, publish SPF and DMARC, leave the SES
sandbox, give the app role `ses:SendRawEmail`, and add the 15-minute
scheduler (`docker exec tanach-study python manage.py send_daily_reminders`).
None of that is applied by this change; the proposed Terraform is described in
the launch notes.

### The perek page for launch (launch slice 08)

- A perek of Nach with no class yet no longer 404s: `web/views/tanach.py`
  `_text_only_perek` renders its Hebrew/English text (from
  `tssite/library/data/tanach/*.json`) with a "class coming soon" note, a
  Sefaria link and previous/next by the sefer's chapter count. A perek past
  the end of the sefer, or a sefer that is not in Nach, is still a 404. The page
  is a `db_page` like the rest and the same for every visitor.
- Every perek page shows its Hebrew name (`tssite/library/hebrew.py`
  `perek_name`, e.g. יהושע ב׳) and a "Read with commentaries on Sefaria" link
  (`tssite/library/sefaria.py`).
- A perek in parts accepts `?part=b`: `site.js` picks that tab on load from
  the tab's `data-part-name`. The query is read only in the browser, so it does
  not change what CloudFront caches.
- Known gap: a perek with only text cannot be marked learned (there is no
  recording to hang the mark on), and tracks skip it.

### See it: pictures on the perek page (release 6, spec 42)

- `tssite.images` holds `Image` (file key on the CDN under `assets/images/`, credit,
  licence, `sensitive`, `rav_flag_*`, `review_status`) and `ImageUse` (which pesukim
  of which perek it illustrates; `suggested`, `confirmed` or `rejected`). The files
  are never in the repo or the image; the database holds the key and pages link to
  `CDN_BASE_URL` (in development, to `LOCAL_CDN_ROOT` served at `/local-cdn/`).
- **What the public sees** (`tssite.images.api.images_for_perek`): a picture whose
  `review_status` is `approved`, whose use is `confirmed`, and, if it is sensitive,
  that has a reviewer and review time on record. Review notes and rav flags are
  never rendered on public pages. A DB constraint stops a sensitive picture being
  approved without a review time.
- **Who approves**: any staff member for an ordinary picture; only the
  "Image reviewers" group for a sensitive one (`tssite.images.review`, used by the
  admin queue at `/admin/tssite/image/review/` and the list actions; the review
  fields are read-only on the form). Approving confirms the picture's suggested
  uses. Editing the credit, licence or flags of an approved picture sends it back to
  the queue; so does an import that changes them.
- **Caching**: the public perek page is the same for every visitor (it never reads
  `request.user`) and is a `db_page`. Staff see pending pictures at
  `/admin/see-it/<sefer>/<perek>/`, a different, never-cached address (`?public=1`
  flips it to the public view). The panel, its script and stylesheet are only in the
  page when the perek has pictures, and nothing shows until `SEE_IT_ENABLED` is on.
- **Importing**: `manage.py import_see_it <pilot.json>` (see
  `tssite/images/importer.py`): validates everything first, stores the files, and
  creates pictures as pending and uses as suggested. Safe to run again.
- **Release 6 foundation (spec 40)**: one migration, `0046_release_6_see_it`, creates
  `Image`, `ImageUse`, `ImageSuggestion` (a proposed match, kept so a rejected one is
  not proposed again), `Place` and `PlaceMention` (specs 43 and 44 add no migration).
  An `ai` picture is always `sensitive` (set in `Image.save`).
- **Importing one picture by address (spec 41)**: `manage.py import_image <url>
  --use "Judges 6:11"` and `/admin/tssite/image/import/` read Wikimedia Commons (the
  `imageinfo` API: `Artist`, `LicenseShortName`, `LicenseUrl`), the Met (Open Access,
  CC0 only) and the Library of Congress (`no known restrictions` only) through a
  `Fetcher` Protocol (`tssite/images/importers.py`). A licence that is not public
  domain, CC0, CC BY or CC BY-SA is refused with a message (D-3). The picture arrives
  pending. The tests use answers saved from the real APIs and make no request.
  The starter list of realia (`tssite/images/data/starter_realia.json`, 51 words,
  edited by Jesse, C-4) and `tssite.images.api.coverage()` say which words have a
  picture. Not done: resizing to 400/800/1600 px (needs Pillow, ask Joey) and the
  UBS MARBLE XML importer (no sample of the file format to build against).
- **The eye and the link-outs (spec 42)**: a pasuk that has a confirmed picture gets
  a small eye (`web/partials/see_it_eye.html`) linking to `#see-it-N`; with
  JavaScript it opens that pasuk's first picture in the lightbox, without it the
  link jumps to the strip. The list of such pasuk numbers is part of the cached page
  (the same for everyone). Pictures carry a `srcset` of the 480 px thumbnail and the
  full file. Under the strip, "More pictures elsewhere" lists the sources we cannot
  copy (`tssite/images/links.py`: BiblePlaces (paid), the IAA, the Israel Museum,
  BibleWalks, BAS, Google Arts & Culture), as credited links. A perek with no pictures
  shows no panel, no eyes and no link-outs. The panel text is English only (not yet in
  the Hebrew interface).
- Thumbnails (480 px) are made outside the app (the repo has no image library) and
  imported from `thumbs/` beside the JSON; a picture with none uses its full file.

### The brand refresh (launch slice 09)

- The logo package (v1.0, the ת with a gold dagesh) lives in
  `web/static/web/brand/`: favicons (`favicon.ico`, `favicon.svg`), the Apple
  touch icon, the manifest icons (`android-chrome-*` with purpose `any`,
  `maskable-icon-*` with purpose `maskable`), the header lockup
  `logo-horizontal.svg` (also `-on-dark`), the tile `icon.svg`, and the
  program lockups in `divisions/` ("a Tanach Study program"). The old
  `web/static/web/icons/` are gone. A marketing `program` block takes
  `brand_logo` (a static path) in place of its CDN `image`; the home page's
  logo and its eight program rows, and the Parasha Plus page, use them.
- `web/static/web/css/brand.css` holds the colors as CSS variables
  (`--ts-teal #00748d`, `--ts-gold #b8893b`, `--ts-spark #f4d58a`,
  `--ts-cream #f6efe0`, `--ts-ink #2b2118`); both base templates load it
  first, and `site.css`, `marketing.css` and `learner.css` use the variables.
  The theme color (pages and manifest) is the teal; the manifest background is
  the cream.
- The program is called "Parasha Plus" (no "Study") in what the pages say.
  Its URLs (`/parasha-plus-study/...`) and its podcast feed's title are
  unchanged; renaming the feed renames the show in podcast apps, so that is a
  decision to take with the podcast listings.
- Other programs (Mishna, Haftara, Parasha, Moadim) keep their colors on the
  study pages, and the other CDN images of the marketing pages (the program
  pages' headers, the Instagram tiles, the social preview image) are as they
  were.

### Setting up Google sign-in

1. In Google Cloud, create an OAuth consent screen (External) with the app name,
   a support email and links to the privacy policy and terms pages, and publish it
   to production (tokens issued in Testing mode expire after seven days). The
   scopes are `openid`, `email` and `profile`, which need no Google review.
2. Create an OAuth client ID of type "Web application" with the authorized
   redirect URI `https://www.tanachstudy.com/accounts/google/login/callback/`. For
   local testing make a second client with
   `http://localhost:8000/accounts/google/login/callback/`.
3. Add `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `ACCOUNTS_HOST` to Parameter
   Store (SecureStrings under `/tanach-study/prod/`), then run the **Deploy**
   workflow.

To try it locally, run the server with `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
and the dev client's values set (and `DEBUG=1`).

### Release 2 tables (week 2, spec 10)

One migration (`0040_release_2_tracks_and_summaries`) adds everything week 2
needs, so the rest of the week ships code only:

- `Schedule.calendar` (`diaspora` | `israel`), `Schedule.is_featured` and
  `Schedule.slug` (unique when not empty). All have database defaults, so the
  launch container can keep inserting schedules while a deploy runs.
- `ScheduleFollow`: a learner following a featured schedule (one row per learner
  and schedule; deleted with either). Read-only in the admin.
- `LearnerSettings.calendar`: the calendar a learner keeps.
- `tssite.content`: `PerekSummary` (one per unit, language and source) and
  `DailyPost` (one per schedule and day). Both start as drafts, are edited in the
  admin with `dir="auto"` textareas, and keep their text when the staff member
  who wrote them is deleted (`created_by` becomes null). `DailyPost.schedule` is
  a string reference so `tssite.content` does not import `tssite.schedules`.

### Player controls (week 2, spec 11)

Every player (`audio_player`, `combo_player`, `teamim_card` and the listens on
Today) includes `web/partials/player_controls.html`: back and forward 15
seconds, play/pause, playback speed and a sleep timer (15, 30, 45 or 60 minutes
of playing, or the end of the recording, then a 4-second fade and pause).
`web/static/web/js/player.js` runs it in the browser only: the speed is kept in
`localStorage` (`ts.speed`) and applied to every `<audio>` on load, on
`loadedmetadata` and on `play`; the Media Session API gets seek back/forward
handlers and the card's title and teacher. Media controls stay left-to-right on
Hebrew pages. Add `?sleeptest=1` to a page for a 10-second sleep option when
checking the timer by hand. The CSS is in `web/static/web/css/player.css`
(loaded by the site and the learner pages).

### Checking media links (week 2, spec 12)

`uv run python manage.py check_media_links [--corpus talmud] [--format csv]`
lists every recording whose audio (the uploaded file on the CDN, or the
external `audio_url`) or video link does not load, then prints a summary line
to stderr (`checked N, ok N, broken N, missing N`). It exits 1 if anything is
broken, unreachable or missing. Each link gets a HEAD (a one-byte
`Range: bytes=0-0` GET when the server answers 403 or 405), with `--timeout`
(10 s) and `--workers` (8) threads. A recording with no file and no URL is
`missing`; a link that answers 4xx/5xx is `broken`; one that times out or fails
to connect is `unreachable`. `--all` lists the good links too; `--limit N`
checks only the first N recordings; `--include-parts-json` also checks the
active links in `web/data/mishna_parts.json` and `talmud_parts.json` against
`--site-url` (https://tanachstudy.com). The CSV is UTF-8 with a byte-order mark
(Excel shows Hebrew titles), with times in UTC ending in `Z`. It is read-only:
it never writes to the database or the bucket. The code is in
`tssite/media/links.py`; tests use a fake `Fetcher`, so CI needs no network.
It has not been run against production.

### Tracks, programs and featured schedules (week 2, spec 13)

`tssite/schedules/tracks.py` lists the eight programs (`PROGRAMS`: key, name,
Hebrew name and brand colour; Today lists a learner's schedules in their
`order`: Nach, then parasha, mishna, daf) and the tracks. A track either walks
its units from the schedule's start date (`units()`, `per_day` a learning day,
skipping Shabbat and yom tov) or is calendar-driven (`day_plan(day,
calendar)`, registered by the module that knows the calendar with
`register()`); `schedule_day` dispatches on it. New keys: `shnayim` (Nach, two a
day, followed rather than started), `emunah` (registered, but its classes are
not catalog recordings yet, so it is not offered), `parasha-plus:<track>`. The
holiday calendar is a parameter everywhere (`learning_dates(...,
calendar="israel")` keeps one day of yom tov, worked out with `hdate`).

Featured schedules are public schedules with `is_featured` and a `slug`.
`manage.py seed_featured_schedules` creates or updates them by slug (safe to
run again; it skips a track this release does not have). The start date of
שניים ליום is `SHNAYIM_START_DATE` (a placeholder, 2026-10-18, until decision
D-11; `--shnayim-start` overrides it).

- `/schedules/` lists the featured schedules first ("Learn together"), each in
  its program colour, then the other public schedules exactly as before (a
  snapshot test, `web/test_data/`, holds the launch output).
- `/schedules/<slug>/` (and `/schedules/<uuid>/` of a featured one) shows
  today's steps, the next two weeks and a Follow button; `/feeds/rss/schedule/<slug>`
  is its feed (the last month).
- `follow.js` asks `GET /accounts/schedules/following/` (through `tsPrivate`,
  so a visitor makes no request) and posts to
  `/accounts/schedules/<uuid>/follow/` or `/unfollow/`; anonymous calls get a
  401 JSON. Only featured schedules can be followed.
- Today shows the learner's own schedule and every schedule they follow. A
  followed schedule's day is the follower's: their time zone and their
  calendar.

### This week's parasha and the daily parasha (week 2, spec 14)

`tssite/schedules/data/parasha_weeks.json` holds every Shabbat from 2020 to
2036, outside Israel and in Israel: the parasha(s) read (as the site's
`(sefer, slug)`, from Hebcal's `parshaNum`), the names, the haftara for
Sephardim and for Ashkenazim, the seven aliyot, or the holiday read instead.
`manage.py generate_parasha_weeks` writes it from Hebcal's leyning API (CC BY
4.0; credited on the page; a polite one request a second, six months a
request). The site never calls Hebcal; a test fails a year before the file runs
out.

`tssite/schedules/parasha.py` registers the calendar-driven track
`parasha-daily`: Sunday (day 1) to Friday (day 6) plays Part k of the six-part
Parasha Study recording of that Shabbat's parasha (both parashot of a double);
a parasha without a recorded part k says to read the aliyot (1+2, 3, 4, 5, 6,
7); Shabbat is `DayKind.REVIEW` with the week's parts; a week whose Shabbat is
yom tov or chol hamoed rests; a weekday yom tov rests ("Catch up on Shabbat").
Each follower gets their own calendar's parasha. Marking a part learned writes
the same `UnitCompletion` and `LearningDay` as Nach, so streaks count it.

`/parasha-study/this-week/` (`?calendar=israel`) shows the parasha, the
haftara (Sephardim first when the customs differ), the six days with today's
part and player (today in New York, like the other public pages), and the
week's Parasha Plus classes.

### Mishna in a year, Mishna Yomit and own pace (spec 15)

`tssite/schedules/mishna_plan.py` registers three Mishna tracks over
`catalog.mishna.mishna_sequence()`: every mishna of the six sedarim in order
(4,187 in the site's texts, Avot with its sixth perek), each with its
recording: the first of the part numbered like the mishna, else the whole-perek
recording; a recording covering several mishnayot plays once; a mishna with no
recording counts as "text only; recording coming". Imported second voices
(series `dana`) are never the default.

- `mishna-year` (shared): each Hebrew year gets one daily number,
  `ceil(4187 / learning days)`, where learning days are the year's days less
  Shabbat and the skip days (outside Israel, so every follower is on the same
  mishna). 5787: 385 − 55 − 11 = 319 days, 14 a day. The plans live in
  `data/mishna_plans.json` and a published year is never recomputed
  (`manage.py generate_mishna_plans` only adds missing years unless
  `--recompute`).
- `mishna-yomit` (shared): `data/mishna_yomit.json`, from Hebcal (CC BY 4.0;
  `generate_mishna_plans --yomit`, one year a request), two a day, every day.
- `mishna-own` (personal): the recorded mishnayot in order, `per_day` a
  learning day from the start date, resting on Shabbat.

`/mishna-study/year/` and `/mishna-study/year/<hebrew-year>/` show the math,
today's range in English and Hebrew letters, the week ahead and the shared
progress. They are a 404, and `seed_featured_schedules` skips `mishna-5787`,
until `MISHNA_YEAR_PUBLISHED=1` (decision D-12; off by default).

`manage.py import_podcast_feed --source dana [--dry-run] [--file feed.xml]`
(`tssite/catalog/podcast_import.py`) reads a teacher's public RSS feed, keeps
items naming him, maps "Daily Mishna #91 Peah 5:4" to mishna/zeraim/peah/5,
part 4, and creates `Recording`s (series `dana`, sequence 900 so they list
after Jesse's, `audio_url` = the enclosure), skipping ones already there.
Writing needs `IMPORT_DANA=1` (decision D-10; off by default); `--dry-run`
only reports.

### Daf Yomi, R. Joseph Salem's archive and own-pace Talmud (spec 16)

`tssite/catalog/talmud.py` has the Daf Yomi cycle as a typed table
(`MASECHTOT`: seder, the site's slug, English and Hebrew names, hdate's name,
the Internet Archive's name, Sefaria's name, last daf). `daf_yomi(day)` reads
`HDate(day).daf_yomi_repr` (every day, Shabbat and Yom Tov too; the same in
Israel). Meilah runs to daf 37 because the cycle numbers Kinnim, Tamid and
Middot as part of it.

`manage.py import_salem_archive [--dry-run] [--refresh]` imports
R. Joseph Salem's 2,311 recordings (Berachot 2 to Menachot 110, and Chullin
2-6; the archive lacks Shabbat 37, 41 and Eruvin 41) from
`tssite/catalog/data/salem_archive.json` (item id and the MP3 name the
archive's metadata gives; `--refresh` rebuilds it, asking the archive only
about new items). It creates the Book/Unit/Part rows a masechet needs, one
`Recording` per daf (series `salem-archive`, `audio_url` =
`https://archive.org/download/<id>/<file>`), and is safe to run again. Imported
Talmud series (`salem-archive`, `soffer`) are on the masechet and daf pages, R.
Joseph Salem first, but never in the site's own Talmud RSS/Atom feeds or `/all`
(they have no file on the CDN). The report-only CSP allows archive.org audio;
SoundCloud hosts are added only with `IMPORT_SOFFER=1`.

`/talmud-study/today/` shows the day's daf (`?date=YYYY-MM-DD`, else today in
New York) with its players, the Sefaria link, and, after Menachot 110, "Not in
the archive yet" with R. Salem's Spotify show. Tracks: `daf-yomi` (shared,
calendar-driven) and `talmud-own:<masechet>` (personal, a daf a step, Salem's
recording first), offered in the schedule picker as "One masechet of Talmud"
for masechtot with recordings. My learning lists the masechtot with dapim
learned ("Your Shas").

`import_podcast_feed --source soffer` reads R. Joey Soffer's SoundCloud RSS,
keeps "Arachin daf 2" items and skips Rashi and Shemirat Halashon; writing
needs `IMPORT_SOFFER=1` (decision D-10; off by default).

### Summaries and the daily post (spec 17)

`tssite/content/views.py` is what pages and emails read: published rows only,
so a draft never leaves the admin. `summaries_for_perek(sefer, perek)` and
`summaries_for_units(ids)` return `SummaryView`s (English first, Hebrew with
`dir="rtl" lang="he"`, mixed text `dir="auto"` per paragraph), each with a credit
line ("From שניים ליום, Yeshivat Har Etzion · link"). `post_for(schedule_id, day)`
is the schedule's published post for its local day.

- Perek page (`web/partials/summary_card.html`) and Today show the summary
  before the audio; Today also shows the post above the day's perakim. The perek
  page is a `db_page`: a newly published summary appears within
  `PAGE_CACHE_SECONDS` (no invalidation yet).
- The reminder email (text and HTML) includes the published post for the
  learner's local day; an unpublished post adds nothing.
- Har Etzion's summaries (any `source_name` containing "Har Etzion") show only a
  one-line excerpt and the link unless `SHNAYIM_FULL_TEXT=1` (decision D-7; off
  by default); our own summary of the same perek and language is shown instead
  when there is one.
- Admin: Perek summaries and Daily posts have Publish / Back to draft actions;
  `/admin/tssite/dailypost/add/?schedule=<id>[&day=YYYY-MM-DD]` is prefilled with
  the day's perakim and their summaries (no `day`: the next learning day, since
  no post is expected on Shabbat or yom tov); the change page shows which date
  New York and Jerusalem are on, and a link to
  `/admin/tssite/dailypost/<id>/whatsapp/` (staff only, plain text: *bold*
  title, English then Hebrew, an RLM around Hebrew words inside English lines,
  the perek links).
- `manage.py import_summaries file.csv [--publish]` (date, sefer, perek,
  language, text, source) creates drafts, never overwrites a published summary,
  and lists the rows it could not map (a perek with no class has no unit yet).

### The perek page as a hub (spec 18)

`/tanach-study/perakim/<sefer>/<perek>/` is blocks in `perek.html`: `summary`
(spec 17), `tabs` (`_tabs.html`: a keyboard-operable tablist, arrow keys, Home
and End; a tab is listed only if it has content: Read, Listen, Watch; See it and
Go deeper are added by appending to `_tabs()` in `web/views/tanach.py` and
including their panel), `text` and `listen`. On a wide screen the text is the
left 60% and the Listen rail (`partials/listen_rail.html`) sticks on the right;
on a phone the rail comes first. The rail lists every recording (the catalog's
order, Tanach Study's own first) with its teacher and a Watch link, and the
teamim readings as their own group. All recordings stay on the page, so picking
a part never hides (and cuts off) the one playing; `perek.js` pauses the others
when one starts and marks `?part=b`. Nothing about the visitor is read: the page
is identical for everyone and sets no cookie. Not done: one `<audio>` reused for
every recording with a docked player (it needs `progress.js`' per-recording
position tracking reworked) and recording lengths (not stored).

### Release 3 tables (week 3, spec 19)

One migration for the whole week, `0041_release_3_video_messaging`; specs 20 to 25 add none. Every new column has a `db_default` (or is nullable) so the previous container can keep inserting rows while a deploy migrates; `web/test_release3.py` does exactly that with raw SQL.

- `tssite.media`: `Video` (a YouTube video: id, title as given, description, duration, playlist ids, `embeddable`) and `VideoLink` (a video tied to a perek, part or teacher; `status` suggested, confirmed or rejected, and only **confirmed** links are shown on the site).
- `tssite.schedules`: `Schedule.media_pref` (listen or watch) and `Schedule.feed_token` (the secret in a private calendar or podcast feed; null until the owner turns it on).
- `tssite.progress`: `LearnerSettings` gets `whatsapp_number` (E.164), `whatsapp_opt_in_at`, `whatsapp_enabled`, `whatsapp_time` (local time in `timezone`), `last_whatsapp_on` (a local date like `last_reminder_on`), `weekly_email_enabled`, `last_weekly_email_on`.
- `tssite.reminders` now has models: `OutboundMessage` (one message on one channel: email, WhatsApp, Telegram or SMS) and `InboundMessage` (a reply). Deleting an account deletes the learner's outbound rows (CASCADE) and, in a `pre_delete` handler, empties the body of their inbound rows; those rows stay with `user` set to null (SET_NULL). Replies from unknown numbers keep only a salted hash of the number; bodies are kept 90 days (the cleanup command comes with spec 22).
- Admin: Videos, Video links (a "Confirm" action and a status filter), Outbound and Inbound messages (read-only).

### YouTube catalog and video links (week 3, spec 20)

`tssite/media/youtube.py` reads the channel into `Video` rows through a `VideoSource` protocol (the real `ApiSource` for the Data API v3, `ExportSource` for a yt-dlp export, a fake in tests; the network is never touched in CI). `sync_youtube` adds and updates only; a video that has left the channel is marked `embeddable=False`, never deleted. It counts quota units (about 170 for the whole channel: 43 pages of uploads, 43 `videos.list` batches, 81 playlist pages, 2 playlist lists; `estimate_quota` is tested to stay under 200). Needs `YOUTUBE_API_KEY` in the environment, or `--from-file`.

`tssite/media/video_mapping.py` ties videos to the library, in order of trust: (1) rules on the title (`Shekalim 5:2 "..." | Jesse Salem | Mishna Study` names its masechet, perek and mishna; `Parashat X Part 3`; `... Daf Yomi`), `confirmed` only when the rule is certain and exactly one unit matches, otherwise `suggested`; (2) every `Recording.video_url` that is a YouTube link becomes a confirmed link to its own part; (3) a `Suggester` for Nach lectures behind a protocol, with a built-in title reader ("Shoftim 6", "שופטים ו׳") that only ever stores `suggested` links (`suggest_video_links`, with `--limit` and `--dry-run`). No AI provider is built in (decision D-18); `--provider ai` stops with that message. `tssite/media/playlists.py` is the typed table of the channel's 62 playlists and what each holds, so a new upload with no reference in its title is still classified (event playlists give `event` links with no perek).

Only `confirmed` links are ever shown: pages read `media.api.confirmed_videos(unit_id)`, which puts Tanach Study's own channel first and skips videos that are not embeddable. A `rejected` link stays in the table so the same guess is not made again. Names are compared without spelling noise (`normalize`: Sukkah is sukka, Bikkurim is bikurim, final letters and geresh ignored; a small alias table maps Shoftim to shofetim, Kilayin to kilayim). Setting `VIDEOS_PAUSE_ON_SHABBAT=1` (decision D-31, OFF by default) makes rule links suggestions on Shabbat and yom tov. On the planning export of 2,120 videos the rules read a reference from 1,458 Mishna Study titles with a known masechet (plus 4 spelled "Kilayin", handled by the alias); the library units they point at exist only in production data.

### Watch tab, today's video and the video pages (week 3, spec 21)

Wherever a **confirmed** `VideoLink` exists the page shows it: the Tanach perek hub gets a Watch tab (the `watch_cards` context key, built by `media.api.videos_for_perek`), and the Mishna perek, Daf, Daf Yomi today and parasha pages get a Watch section under the players. A recording's own `video_url` is kept as a plain link when no confirmed video has the same YouTube id. `partials/watch_tab.html` renders a thumbnail from `i.ytimg.com` that links to YouTube (so it works without script); `lite-youtube.js` (first-party, no third-party script) swaps in the privacy-enhanced `youtube-nocookie.com` player when it is pressed, so nothing but the thumbnail is requested before a click. The report-only CSP gained `i.ytimg.com` (img-src) and `www.youtube-nocookie.com` (frame-src). Only confirmed, embeddable videos render; a video the sync marked not embeddable is hidden (it is the same flag as "gone from the channel", so no link out to a dead video). Order: Tanach Study's own channel first, then newest.

`/videos/` (the library by what each video teaches) and `/videos/events/` (event playlists newest first, from the playlist table) are public `db_page`s.

Listen or watch: `Schedule.media_pref`, set by the owner with `POST /accounts/schedule/<uuid>/media/` (`media=listen|watch`; a plain form post from the schedule page, or JSON with `Accept: application/json`; 404 for anyone else's or a featured schedule). With Watch, Today shows the first confirmed video of each perek in place of the audio (the audio still plays when a perek has no confirmed video, and the audio players stay below it), and the daily reminder email gets a `youtu.be` link per perek with a video ("Listen instead" replaces "Listen now"). A follower of a featured schedule stays on Listen: the preference lives on the schedule row, which is shared.

## WhatsApp (Spec 22)

Three layers, each usable without the next:

1. **Group link.** `WHATSAPP_GROUP_URL` (environment) adds a "Join the WhatsApp group" button to /signup/, Today and /accounts/reminders/. Empty means no button.
2. **A personal daily message** (`send_daily_whatsapp`, every 15 minutes next to `send_daily_reminders`). Same rules as the email: the learner's `whatsapp_time` and time zone, noon on Fridays and before yom tov, once a day (`last_whatsapp_on` is claimed first and released if the send fails), nothing on Shabbat, yom tov, a pause or before the start. `WHATSAPP_DAILY_CAP` stops a run after N messages. Every attempt is an `OutboundMessage` row; the webhook moves it to delivered/read/failed. Numbers are linked on the reminders page with a 6-digit code sent by template and kept in a signed session value (10 minutes, five tries, one a minute, five a day); a number belongs to one learner.
3. **Replies** (`/hooks/whatsapp/`, `web/views/webhooks.py`). `parse_intent` reads English and Hebrew: done / סיימתי / ✅ marks today's perakim learned (once; a second "done" says "Already marked"), stop / עצור turns the messages off, help, and anything longer than three words is stored as a *question* for Ask (spec 52). On Shabbat and yom tov a reply is stored with `handled_at` empty and answered by the next `send_daily_whatsapp` after it ends; STOP is honoured at once and only its confirmation waits. A sender that is not a learner gets a generic answer and only a salted hash of the number is kept. `prune_messages` (daily) empties inbound bodies older than `MESSAGE_RETENTION_DAYS` (90).

Everything but layer 1 is behind `WHATSAPP_ENABLED` (**off**, decision D-6): no form, the command refuses to run (`--dry-run` still works), the webhook is a 404. The webhook checks `X-Hub-Signature-256` with `WHATSAPP_APP_SECRET` and the GET verification with `WHATSAPP_VERIFY_TOKEN`. It needs a CloudFront behaviour for `/hooks/*` (POST, no cache, forward that header): infra change D-13. Sending goes through the `WhatsAppSender` protocol (`CloudApiSender`; `FakeSender` in tests), so no test touches the network and none was run against Meta.

Template text for Meta to approve (utility category):

- `tanach_daily` (en): "Good morning! Today's Tanach Study: {{1}}. Open it here: {{2}}  Reply *done* when you've learned, or *stop* to turn this off."
- `tanach_code` (en): "{{1}} is your Tanach Study verification code. It expires in 10 minutes."

## Print center (Spec 23)

`/print/perek/<sefer>/<perek>/` (one perek of Nach, cached like the perek page), `/print/week/?schedule=<slug>&week=<YYYY-MM-DD>` (a featured schedule's week) and `/accounts/print/week/` (the schedules a learner keeps, private) are plain HTML pages for the browser's Print or Save as PDF (`web/views/print.py`, `web/templates/web/print/`, `web/static/web/css/print.css`). A week is Sunday to Friday in the schedule's (or learner's) time zone; the packet is a cover (dates, the coming parasha, the haftara Sephardic reading first, each day or the yom tov that has no class), then one sheet per perek, each followed by its published summaries on a sheet of their own. Every sheet ends "Contains words of Torah: please treat with respect" in both languages.

**שמות הקודש.** Every printed verse and summary goes through `tssite.library.sheimot.print_safe` (Hebrew) or `print_safe_english`; screen pages never call them (a test patches both and loads the perek page). The module's docstring is the table: it reads consonants, keeps vowels, and leaves what it cannot be sure of (אֲדֹנִי, שָׂדַי, אֶל, צִבְאוֹת). A test runs it over every verse of Torah, Neviim and Ketuvim and fails if a Name is left. It is the table of the spec plus the suffixed forms of אלהים (אלהי, אלהינו…), the Aramaic אֱלָהָא, a few more אֵל phrases and the English (L-RD, G-d), which a rav has to confirm (D-17). Everything is behind `PRINT_CENTER_ENABLED` (**off**): the three addresses are 404s and no page links to them.

**Fitting a page.** `fit_size` picks the largest Hebrew size (11 to 7.5 pt) at which the perek fits one sheet, from the characters per line and the lines per page, fitted to Chrome's PDF output over 20 perakim (9 of the 408 size and page-count pairs were off by a page, 4 of them too optimistic; the browser has the last word). Hebrew beside English fits one page only for short perakim (Shofetim 6, 40 verses, needs two); `?text=he` (Hebrew only, two flowing columns) fits Shofetim 6 at 11 pt, Tehillim 119 takes two pages that way. A longer perek prints with a note saying so.

## Pauses, calendar feed and catching up (Spec 24)

- **Pause.** `schedules.add_pause(schedule, first, last)` stores `end_date = last + 1`, the day the class resumes, so it skips `end - start` days (at least one). A pause is at most 60 days, may not start before the schedule, and may not overlap another (`PauseError` with a sentence the page shows). `pause_through` is the catch-up shift: it merges the pauses it touches and has no cap. Lessons after a pause move by the learning days inside it (Shabbat and yom tov days are not learning days).
- **Catch up without guilt.** `progress.catch_up_queue(user, schedule, today)` lists the perakim due before today that are not learned, oldest first (completions before the schedule began do not count). `shift_schedule` pauses from the schedule start through today, so Today shows the first unlearned perek. It lives in `progress` because it reads completions and `progress` may import `schedules`, not the reverse. Today shows a count and one button, with no red and no "behind". The window is "since the schedule began" (it was two weeks).
- **Calendar feed.** `/feeds/ics/schedule/<token>.ics` is private (`Cache-Control: private, no-store`, 404 for an unknown or rotated token or an archived schedule); `/feeds/ics/featured/<slug>.ics` is public and cached. 60 days of all-day events with the Hebrew name first, no Shabbat and no paused days. The token is `Schedule.feed_token` (spec 19): on, new link (the old one stops), off. CloudFront needs a behaviour for `/feeds/ics/*` (decision D-13).
- **Tests.** `web/test_schedule_tools.py`, `tssite/test_ics.py`. The calendar tests use a structural RFC 5545 checker, not a real Google or Apple Calendar import.

## Weekly email: "Your week in Tanach" (Spec 25)

- **Who and when.** `reminders.send_due_weekly(now)` (`manage.py send_weekly_email`, run every 15 minutes next to `send_daily_reminders`) emails learners with `LearnerSettings.weekly_email_enabled` on a local Sunday from `WEEKLY_EMAIL_HOUR` (8) for `REMINDER_WINDOW_HOURS`. If Sunday is a yom tov it goes on the next weekday that is not Shabbat or yom tov (`send_day`). `last_weekly_email_on` (claimed before sending, released on failure) makes it one a week. Same verified-email rule, List-Unsubscribe and one-click POST as the daily email.
- **Content.** The week that just ended, local Sunday to Saturday: perakim learned and time listened (`progress.week_totals`, the same function "My learning" uses for its "This week" line), the streak, the seven days with Shabbat and yom tov marked as rest, the next lesson of the active schedule (Hebrew in `dir="rtl"` spans in the HTML) and one encouraging line. No comparisons.
- **Quiet weeks.** A learner with nothing last week gets no email. After four weeks with nothing they get one "we saved your place" note (an `OutboundMessage` with `provider_id="saved-place"`; no new column), then nothing until they learn again. A learner who never learned gets nothing.
- **Settings.** A checkbox on `/accounts/reminders/`. The weekly email's unsubscribe link carries `?list=weekly` and stops only the weekly email (the daily link only the daily one).
- **Not done.** No Motzaei Shabbat timing (the spec leaves it out). The scheduler entry for `send_weekly_email` is an infra step for Joey.

## Print extras (Track A, N2)

- **QR codes.** Each perek page of the sefer packet (`/print/sefer/<book>/`) ends with a QR code that opens that perek's page, plus the address in words. `web/qr.py` draws it with `segno` (pure Python, pinned in `pyproject.toml`) as inline black-on-white SVG, so it prints crisp and needs no file or network.
- **Friday packet email (off).** `reminders.send_due_friday_packets(now)` (`manage.py send_friday_packet`, every 15 minutes next to the other two senders) emails opted-in learners the week's perakim and summaries on Friday morning. Needs `FRIDAY_PACKET_ENABLED` and `PRINT_CENTER_ENABLED` (D-17) and, to actually send, `REMINDERS_ENABLED` and SES. It never sends on Shabbat or a yom tov (a Friday yom tov moves it to the day before) and runs every Name of God through `print_safe`. Opt-in is `LearnerSettings.friday_packet_enabled` (migration `0047_friday_packet`); its unsubscribe link carries `?list=friday`. The scheduler entry is an infra step for Joey.

### Release 4 tables (week 4, spec 26)

One migration for the whole week, `0044_release_4_library_and_links`; every new column has a `db_default` (or is null), so the previous container keeps inserting while Deploy migrates. Specs 27 to 33 add none.

- **`Teacher`**: `slug` (unique once set; empty rows do not collide), `tradition` (`sephardic`, `ashkenazic` or empty: every teacher list sorts Sephardic first), `website_url`, `podcast_url`, `youtube_url`, `articles_url`, `is_active`. The slug is filled by `manage.py backfill_teacher_slugs` (not by the migration) from `people.teacher_slug`, the same function `/teachers/<slug>/` uses today. It is idempotent, keeps a slug a person chose, and reports and skips a teacher whose name makes a slug that is already taken (the page treats two rows with one name as one person; the first row wins). Run it once after deploy; `--dry-run` shows what it would do.
- **`Recording`**: `description`, `topics` (a JSON list of strings), `duration_seconds`.
- **`content.BookIntro`** (book, language) unique: `summary`, `body`, `timeline` and `key_people` (one entry per line, "year or name | what"), `map_url`, `status`, `published_at`.
- **Import of intros:** `manage.py import_book_intros file.json [--dry-run] [--publish]`. The JSON is an object with an `intros` array (or a bare array); each item needs `book` (library slug) and `language` (`en` or `he`), and may have `summary`, `body`, `timeline`, `key_people` and `map_url`. Matched by (book, language). Rows are created or updated as drafts unless `--publish`; a published intro is never overwritten without `--publish`. `status` and `published_at` in the file are ignored. Unknown books, bad languages, invalid map URLs and unchanged rows are reported and skipped. `--dry-run` reports what would be created, updated or skipped and writes nothing.
- **`content.ExternalResource`** (a site we link to, with the `permission` we have: `none`, `link-only` (the default), `excerpt`, `embed`, `full`) and **`content.ExternalLink`** (a page of it about a sefer, perek, mishna or daf, with a one or two line `synopsis`; draft until published; a link with no synopsis cannot be published from the admin). Index on (unit, status).
- **Admin:** Teacher gets tradition, the four links and the slug; BookIntro textareas are `dir="auto"`; ExternalLink has a "Needs a synopsis" filter and publish actions.
- **Tests:** `web/test_release4.py` (old-code inserts, constraints, the back-fill on 54 teachers against `catalog.teachers.slug_of` and the real `/teachers/<slug>/` pages, admin pages and actions).

## Search (week 4, spec 27)

One box (in the top bar and on `/search/`) that understands, in this order:

1. **A reference** (`tssite/library/refs.py`): "Ruth 2", "רות ב", "rut 2", "Shmuel Bet 3", "I Samuel 3:4", "שמואל א׳ ג׳", "תהלים קיט". English and Hebrew names, the usual spellings and short forms, chapters as numbers or Hebrew letters. A perek of Nach redirects (302) to its page. "Samuel 3" with no number offers both books. A book alone, or any Torah reference, is shown as a card (Torah goes to Sefaria: the site has no perek pages for it). A chapter or verse the book does not have is not a reference.
2. **An exact Hebrew phrase** (`tssite/library/search.py`): the 23,206 pesukim of the text files are reduced to consonants once per process (about 0.5 s on first use), and a query is a whole-word substring test (3 to 15 ms). Pointing, trope, ketiv/qere brackets, paseq and sof pasuk are ignored; maqaf is a word break; final letters stay as written. The hits come back in Tanach order with the matched words in `<mark>` in the pointed text; each Nach hit shows the perek's first class, Sephardic teachers first. One word of fewer than four letters is refused with a hint. "Yehoshua חזק ואמץ" searches only Joshua. `/search/phrase/?q=&scope=tanach|torah|neviim|ketuvim` is the page the "Find in Tanach" button opens. `חזק ואמץ` finds 9 places (the mockup's fixtures); the user story's "20" would need roots.
3. **Classes and teachers** (`tssite/catalog/search.py`): every word must be in the sefer or perek title, the teacher's name, the description or the topics (so spec 26's fields are what make this useful). Sephardic teachers first, then teachers with no tradition set, then the rest. Talmud classes are not searched yet.

`/search/suggest/?q=` returns `{"items": [{kind, label, url}]}` for the box; the box does not call it yet. `web/static/web/js/phrase-select.js` shows "Find in Tanach" over a selection of Hebrew text on a perek page (no request until the button is pressed). Search pages are the same for everyone, cached like other database pages, and carry `X-Robots-Tag: noindex`.

**Roots and similar phrases (J19e)** are links to Sefaria's lemmatized search and to Dicta for the same phrase. The Sefaria link's parameters and the Dicta link (`?q=`) are not verified against the live sites. An in-house root search waits for Dicta access (D-24).

## The library (week 4, spec 28)

`/library/` lists every recording of every program in one place, instead of a page per program. It is server-rendered and the filters are a plain `GET` form (they work without JavaScript; the filter panel is a `<details>` that is closed on a phone until a filter is on). The query string is part of the address, so every filtered page caches like any other `db_page`: **confirm with Joey (D-13) that CloudFront forwards the query string in the cache key**, or two filters will share a page.

| Query | What |
|---|---|
| `program` | `tanach`, `tehillim`, `parasha`, `parasha-plus`, `mishna`, `talmud` (the track programs' keys; Tanach leaves Tehillim out because it is its own program). A program with no recording gets no chip. |
| `teacher` | the teacher's page slug (`/teachers/<slug>/`); a person with two rows is one choice |
| `sefer` | the book's slug within the program (Hebrew and English names are shown) |
| `video=1` | the perek has a confirmed, embeddable video (spec 20/21), or the recording has its own `video_url` |
| `teamim=1` | the recording has a teamim reading |
| `sort` | `site` (default) or `newest` |
| `page` | 50 to a page; a page past the end is the last page |

`tssite/catalog/library.py` does the work in five queries however many rows there are (count, the page with the teacher, nodes, video and teamim flags, and the lists for the filters), and `assertNumQueries` pins that. In the default order a Sephardic teacher's class comes before another teacher's class on the same perek (`Teacher.tradition`), and the teacher filter lists Sephardic teachers first. Test classes, introductions (`unit 0`) and "Testing" teachers are left out. Each row has an inline `<audio>` (`preload="none"`, `data-recording-id` so progress.js saves the position); playing one pauses the others (`library.js`).

The teacher filter uses the same name-derived slug as the Teachers page, not the new `Teacher.slug` column (spec 29 moves the pages to that column).

## Teacher pages and the teachers on a perek (week 4, spec 29)

- **A teacher's page** (`/teachers/<slug>/`) shows the bio only if there is one (`dir="auto"`, so a Hebrew bio reads right to left), a row of their own public output (Podcast, YouTube, Articles, Website: only the ones filled in on the Teacher row, each `rel="noopener"`), and **what they teach here**: the programs in the site's order, each with its sefarim (Hebrew and English names) and how many classes, computed from the recordings (`catalog.teachers.sefarim_taught`; introductions and Testing classes are not counted; a person written as two rows counts once). Every sefer links to the library filtered to that teacher and sefer. A teacher with nothing filled in shows no empty heading.
- **The Teachers list** is ordered Sephardic first, then the rest, each group alphabetical as before (`ordered_for_list`; the stable sort changes nothing until a tradition is set in the admin).
- **On a perek** the classes are ordered Sephardic teachers first (`nach_perek_records`), so the first player and the Listen rail follow the rule; the teacher's name in the rail now links to their page.
- **Other good teachers on the perek (J1e)** are outside teachers: an `ExternalResource` of kind `teacher` and its published `ExternalLink`s (with a synopsis; a resource with permission `none` is never shown). The block ("Other teachers on this perek") is behind `OUTSIDE_TEACHERS_ENABLED` (**off**) until Jesse names the teachers (D-25); with it off the perek page is unchanged. Spec 32's "Go further" block must leave kind `teacher` resources out, this block lists them.
- The teacher page still finds the teacher by the name-derived slug; the `Teacher.slug` column is filled by `backfill_teacher_slugs` and not read yet.

## What each class is about (week 4, spec 30)

Every recording can carry a short `description` and `topics` (spec 26's columns). People write them (or review a draft later, spec 49); this spec stores and shows them.

- **Admin:** the Recording page has a description box (`dir="auto"`) and **Topics typed as tags** ("courage, the fleece test"; stored as a clean list: lower-case, no repeats, at most 12 of 40 characters). The list has a "Described" column, a "Needs a description" filter and searches the description.
- **Where it shows:** under the teacher's name in the perek page's Listen rail (with the tags, and a Hebrew name beside a tag that has one in `tssite/media/topics.py`'s `TOPIC_HEBREW`, a starter table to extend), in the library rows, in search (spec 27), and in the feeds.
- **Feeds** (`tssite/feeds/about.py`): the description is added to each item of the Tanach and All feeds (above the audio player), the Mishna, Parasha and Parasha Plus podcast feeds (after the title line) and the Talmud feeds (after the title). It is escaped (a `<script>` in a description is text), line breaks become `<br />`, and **an item with no description is byte for byte what it was**, which the tests check by clearing the descriptions and comparing the feeds. Not done: `xml:lang` on an item whose description is only Hebrew (the RSS item has no place for it; Atom could carry it on `<summary>`; ask Joey if it matters to a podcast app).
- **Import:** `manage.py import_descriptions file.csv [--dry-run]`. The class is named by `recording_id`, or by `program` (`tanach`, `tehillim`, `parasha`, `parasha-plus`, `mishna`, `talmud`), `sefer`, `perek` and, when a perek has several classes, `part` and `teacher` (page slug or last name). `description` and `topics` (`;`, `,` or `|` between tags) fill the class; **a blank cell changes nothing**, so importing the same file again changes nothing; rows that match no class, or several (it lists the ids), are reported and skipped. `Lesson` (and `TalmudLesson`) now carry `description`, `topics` and `duration_seconds`.
- Not done: the one-line description on the sefer page's perek list (needs the first class per perek there; the library and the Listen rail carry it).

## Sefer pages, the intros page and the sefer packet (week 4, spec 31)

- **The sefer page** (`/tanach-study/sefarim/<sefer>/`) opens with "About this sefer" when the book has a **published** `BookIntro`: the summary, the intro paragraphs (a blank line between paragraphs), a timeline and key people (one `year or name | what` per line; a line with no `|` is all "what"), a map link, and "Introductions elsewhere": the published `ExternalLink`s on the book that have a synopsis (a resource with permission `none` is never shown; the staff's `sort` sets the order, so put Sephardic teachers' shiurim first). No intro, no block. English is used if there is one, else Hebrew (shown right to left). The Hebrew name sits beside the title.
- **Progress** on the sefer page is not in the page (it is cached and the same for everyone): each perek link carries a `data-recording-id` and `sefer.js` asks `/accounts/progress/` only when someone is signed in, then ticks the perakim learned.
- **The page of intros** (`/tanach-study/intros/`): every sefer of Nach in the site's order, in four groups (Neviim Rishonim, Aharonim, Trei Asar, Ketuvim), with the introduction or "Introduction coming soon". That is 34 books (the twelve prophets of Trei Asar are listed one by one, as the library names them). Only a sefer with classes links to its page. The Torah is not on this page (it has parashot, not these pages).
- **The sefer packet** (`/print/sefer/<sefer>/`, browser Print or Save as PDF): a cover, the introduction (if any), and a page for each perek of the text with its published summaries (or "No summary of this perek yet.") and its address. It goes through `print_safe` / `print_safe_english` like the other print pages and is **behind `PRINT_CENTER_ENABLED` (off, D-17)**: 404 until then, and no page links to it. **No QR codes**: they need a new library (`segno` is the one the spec suggests; **ask Joey**), so each page prints the perek's address instead.
- Not done: the Intro tab on the perek page (p.8), the maps and family charts (J1h, J26c: only a map link per book).

## Go further (week 4, spec 32)

Every perek of Nach (with or without a class), every perek of Mishna and every daf has a **Go further** block of good places outside Tanach Study, each with its credit and a line on what it is. On a perek it is the last tab (Read and Listen come first, so it is closed by default); on a Mishna perek and a daf it is a collapsed block under the text. **Links only**: nothing is embedded or copied, so there is no new frame host (`frame-src` is unchanged) and every link opens in a new tab with `rel="noopener"`.

- **Computed links** (`tssite/content/further.py`) need no rows: Sefaria, AlHaTorah (`mg.alhatorah.org/Tanakh/<Name>/<n>`), hatanakh.com (Herzog's zero-based `{book}.{perek-1}.0`: Joshua 1 is `5.0.0`; plus their map), 929 (page = the chapter's number from Genesis 1 = 1 to II Chronicles 36 = 929; Hebrew, so marked "עברית"), the Koren Jerusalem Bible on Sefaria. Mishna: the text, Bartenura and Mishnah Yomit on Sefaria. Daf: Kollel Iyun Hadaf (the masechet's page where we found it, else the front page).
- **Curated links** are `ExternalLink` rows (admin, or `import_external_links FILE.csv [--dry-run]`). They show when `status` is published; with no synopsis they show the title only; a draft never shows. Where they show: a link on a perek (`unit`), on a whole sefer (`book`: it shows on each of its perakim), a mishna (`mishna_ref` = `berachot.1` or `berachot.1.2`, by the site's mishna slugs) or a daf (`daf_ref` = `berachot.2`, by the site's talmud slugs). Resources of kind `teacher` are left to the "Other teachers" block (spec 29).
- **CSV columns:** `resource` (key), `url` (https), one of `sefer`(+`perek`) / `mishna_ref` / `daf_ref`, and optionally `title`, `synopsis`, `language` (en or he), `status` (draft unless it says published), `sort`. A link is found by resource and url; running it again changes nothing; a published link is never changed by an import. Bad rows are listed, not guessed.
- **`seed_external_resources`** creates the resources (all link-only) and never resets a permission a person has recorded. A resource whose permission is "none" is never linked, computed or curated.
- **Order:** Tanach Study's own, then Sephardic teachers and institutions (`birkat-moshe`, `sabato`), then the other curated links in the staff's `sort` order, then the computed tools.
- **Setting `GO_FURTHER_STEINSALTZ_ENABLED`** (off): Steinsaltz on Sefaria, until D-9 is answered and the address is checked.
- **Not verified from here:** Sefaria blocked the box's checks and hatanakh.com answers bots with a 247 page, so the Sefaria `with=`, Koren `ven=` and Steinsaltz addresses, and the hatanakh numbers after II Kings (10), are untested against the live sites. Only Joshua is checked for AlHaTorah's names. 929's numbers were checked at 16 pages. **Not done:** one Kollel Iyun Hadaf page per daf (the site's per-daf addresses are not uniform), per-verse Steinsaltz and Koren links, and a hatanakh map filtered to the perek (the map has no address for that that we know).

## Citation linker and people and places (week 4, spec 33)

- **Sefaria's Linker v3** turns a citation in a summary, a sefer intro, a teacher's bio or a class description ("Genesis 22:2", "בראשית כב") into a link that opens the text in a pop-up (`mode: popup-click`). It loads on the perek page, the sefer page and the teacher page only (never on the admin, `/accounts/` or the print pages) through `web/partials/sefaria_linker.html`: Sefaria's script, then our `sefaria-linker-init.js` (options in a file, no inline script). The perek's text (`[data-text-viewer]`), the menu and the players are excluded, so the Hebrew text is never altered. Pages that load it say "Citations linked by Sefaria".
- **It is OFF** (`SEFARIA_LINKER_ENABLED=1` turns it on). It loads a script from sefaria.org and tells Sefaria each page address and the citations found, and nobody has tried it in a browser yet (the box cannot reach it), so try it on a staging page first. The enforced Content-Security-Policy has no `script-src` and is unchanged; the report-only one now lists `https://www.sefaria.org` in `script-src` and `connect-src`, so its violation reports show what a strict policy would need.
- **People and places** (`tssite/library/topics.py`, `_people_places.html`): a perek page lists up to eight people (first) and places, each linked to `sefaria.org/topics/<slug>`, from `tssite/library/data/topics.json`. Nothing is requested from Sefaria when a page is shown. The file in the repo is a **starter** of three perakim whose topic pages were checked by hand (Judges 6: Gideon; Joshua 2 and 6: Jericho). **To fill it in**, run `python manage.py generate_topics [--sefer yehoshua] [--places places.txt] [--out FILE]` on a machine that can reach Sefaria's API: it reads `ref-topic-links` for every perek of Nach, keeps the topics Sefaria marks as people, and keeps as places only the slugs listed in `places.txt` (Sefaria's topic data does not say which topics are places), then rewrites the file. The command's fetch was tested only against a stand-in, not against Sefaria, whose `ref-topic-links` endpoint answered with an error from the box.

## Release 5: reading (week 5)

**Spec 34, the foundation.** One migration for the week (`0045_release_5_reading`):

- `ContinuousPlayback` (progress): one row per learner, the teamim reading they
  stopped in and the second, for the continuous reading (spec 35).
- `LearnerSettings.ui_language` (`en` or `he`) and `LearnerSettings.text_prefs`
  (JSON). `tssite.progress.prefs.TextPrefs` (pydantic) is the shape of
  `text_prefs`: `teamim`, `nikud`, `size`, `layout`, `high_contrast`.
  `read_prefs()` validates on read and falls back to the default for any key
  that is not valid.

**The text with טעמים** is `tssite/library/data/tanach_teamim/*.json`, the same
grouping and shape as `data/tanach` plus `marks` (the paragraph mark after each
verse: `petucha`, `setuma` or `none`) and `ketiv_qere` (pairs by `chapter:verse`;
the text holds the qere). It is "Miqra according to the Masorah" from Sefaria's
public export under CC BY-SA 4.0 (`LICENSE.md` beside the data; the credit is
shown on every page that shows it). Rebuild with `manage.py import_mam_text`; it
checks the verse count of all 929 perakim against `data/tanach` and refuses to
write anything if one differs. `data/tanach` stays as it is for search, print
and the verse-by-verse text: the two editions differ in spelling or reading in
about 5% of verses (1,136 of 23,206 after the ketiv/qere are lined up), which the
import prints.

### Spec 35: the continuous טעמים reading

`/tanach-study/teamim/` (cached `db_page`) plays Tanach with טעמים in order, each
perek after the last. `tssite/catalog/teamim.py` builds the sequence from the
database: Nach is one stop per perek (from the library's chapter counts, so a
perek with no recording is a visible gap); the Torah's classes are by parasha
and part, so the Torah is one stop per part that has a reading, plus a gap for
each chapter that no reading covers verse by verse. When a perek has several
readings the Sephardic reader is first. `?scope=` is `all`, `torah`, `neviim`,
`ketuvim` or `sefer:<slug>`; `?start=<key>` begins there.

`web/static/web/js/continuous.js` advances on `ended`, shows a gap card with
"Skip ahead" (automatic after 5 seconds) or "Read the text" (the perek from the
`tanach_teamim` data, `/tanach-study/teamim/text/<sefer>/<perek>/`), preloads the
next perek at 30 seconds, sets Media Session next/previous, and offers "Stop at
the end of this sefer". It keeps the place every 15 seconds and on pause or close:
signed in, in `ContinuousPlayback` through `GET/POST /accounts/teamim/state/`
(private, never cached); signed out, in `localStorage` (`ts.teamim`). The
signed-in place wins when both exist. `player.js` sets `data-slept-at-end` on
the audio when the sleep timer's "end of recording" fires, so the next perek does
not start. `/tanach-study/teamim/coverage/` is the map of what is recorded,
counted from the database.

### Spec 36: reading the text

The Nach perek page shows the Hebrew of **Miqra according to the Masorah**
(`tanach_teamim`, spec 34) with its paragraph marks; the English is still
`data/tanach` (the two have the same verse count in every perek). The HTML is the
same for every visitor and carries the **טעמים**; `web/static/web/js/text-prefs.js`
takes the marks off (`U+0591–U+05AF`, and the vowels `U+05B0–U+05BD`, `U+05BF`,
`U+05C1`, `U+05C2`, `U+05C4`, `U+05C5`, `U+05C7` when vowels are off) unless the
learner switched them on, so the default is vowels without טעמים. Until the
script has run the Hebrew is hidden for under a second (`text.css`) so the marks
never flash; with no script it appears after 0.8 s with the טעמים: that is the
trade-off of one cached page. `tssite/library/mam.py` has the Python mirrors
(`strip_teamim`, `strip_nikud`); a test checks the two character classes agree.

The toolbar (`partials/text_toolbar.html`) has טעמים, vowels, Sections, Whole
perek, Stacked (the parallel layout one above the other), High contrast and four
sizes (S/M/L/XL by `--text-scale`). A petucha or setuma is a visual break and a
small פ or ס. "Sections" shows each section's number and, from
`tssite/library/data/sections.json` (`{"<sefer>/<perek>": [{"verse", "en", "he"}]}`,
empty until someone writes titles), its title. "Whole perek" is the Hebrew as
paragraphs with Hebrew-letter verse numbers, English beside or below. The choices
are in `localStorage` (`ts.text`) and, signed in, in `LearnerSettings.text_prefs`
through `GET/POST /accounts/preferences/` (private; the saved ones win). Print
(`/print/…`) and search keep reading `data/tanach`. The torah (parasha) pages are
not changed yet; spec 37's tikkun view is the Torah reading view.

### Spec 37: the tikkun view

`/parasha-study/perakim/<sefer>/<parasha>/tikkun/` (cached `db_page`; `?part=N`
for one of the parts) has two columns: the letters as a Torah scroll has them
(`tssite/library/tikkun.py`: no vowels, no טעמים, the maqaf becomes a space, no
sof pasuk or paseq; a ketiv is written, not the qere) and the text with ניקוד and
טעמים. Phase one is verse-aligned rows, not column-by-column scroll layout. A
petucha is a line end with a gap and a setuma a gap inside the line; marks inside
a verse (11 verses in the Torah, e.g. Bereshit 35:22; 169 in the Tanach)
are kept by `import_mam_text` as `inner_marks` (the number of words before the
mark) and break the line in the plain column. A part runs from its own first
verse to its own last (unlike the parasha page's text, which starts a part at
verse 1 of its first chapter). On a phone one column shows at a time with a big
toggle; on a wide screen both show, the plain one on the right, with a button to
swap them. The font is the free serif stack of the site (D-15: no licensed סת״ם web
font yet; the plain column is not a scribal hand).

### Spec 38: the Hebrew interface and an accessibility pass

**The language is the address.** `/he/<same path>/` is the Hebrew page and the
unprefixed path is the English one; each is its own cacheable page, and
`<link rel="alternate" hreflang>` ties them together. Nothing reads a cookie or
`Accept-Language`, and `LocaleMiddleware` is not used (it adds `Vary`, and CloudFront
shares each page between visitors): `web.middleware.UrlLanguageMiddleware` activates
Hebrew only for a `/he/` path. The public routes are `web.urls.localized_patterns`,
mounted in `tsAdmin/urls.py` with `i18n_patterns(prefix_default_language=False)`;
`urlpatterns` there holds what has one address whatever the language (WhatsApp
hook, print pages, robots, manifest, service worker, offline page, JSON for search
suggestions and the teamim gap text, old redirects). `LANGUAGE_CODE` is now `en`
(the schedule feed keeps `en-us` on its own).

**Behind a setting (D-32).** `HEBREW_INTERFACE_ENABLED` (env `HEBREW_INTERFACE_ENABLED=1`)
is off by default: `/he/` is a 404, there is no switch, no `hreflang`, nothing links
to it. `web/context_processors.interface_language` gives each page `ui_lang`,
`ui_dir`, the switch (a plain link, shown only where the other language has a
route) and the alternates, all from the address. Internal links in translated
templates go through `{{ path|lang_url }}` (`web/i18n.py`), which adds `/he` only when
that page exists in Hebrew.

**Strings.** `{% translate %}` and `{% blocktranslate %}` in the two layouts
(`web/base.html`, `marketing/base.html`), nav, footer, the perek page and its
toolbar, listen rail, player controls, people and places and "Go further";
`web/locale/he/LC_MESSAGES/django.po`. The image has no GNU gettext, so
`python manage.py compile_po` writes `django.mo` and both are committed; a test
fails when a marked string has no Hebrew, a Hebrew string is stale, or the `.mo`
is not the compiled `.po`. A native reader should review the Hebrew before launch.
Marketing copy is not translated (C-10): `/he/<page>/` shows the Hebrew chrome, a
note in Hebrew and the English body in a `lang="en" dir="ltr"` block. The learner's
own pages (`/accounts/...`) are unprefixed and follow `LearnerSettings.ui_language`
(`POST /accounts/preferences/ {"ui_language": "he"}`); their chrome is Hebrew, their
body strings are not translated yet. Strings made by scripts (the "Learned" button
after a click, the player's status text) are English.

**Right to left.** `<html lang dir>` comes from the page language; `rtl.css` (loaded
only when `dir=rtl`) flips Materialize's floats and offsets and keeps media controls
left to right; the site's own CSS is on logical properties where it had `left` or
`right`. Names of teachers inside Hebrew sentences are wrapped in `<bdi>`.

**Accessibility.** A skip link and `<main id="main" tabindex="-1">` on both layouts,
a real `<button aria-expanded>` for the mobile menu (it was a `<span>`), visible
`:focus-visible` everywhere, `prefers-reduced-motion`, `forced-colors`, a named
link for each Instagram photo on the home page. Gold text failed contrast
(`--ts-gold` is 2.8:1 on cream), so words use `--ts-gold-text` (5.1:1) and
`--ts-gold` is for borders and fills. `web/test_hebrew_interface.py` checks `lang`,
`dir`, one `<main>`, the skip link, alt text, field labels, names on links and
buttons, unique ids on 13 public pages in both languages, and the contrast of the
brand colours. It is not a replacement for an axe run with a browser (axe was not
available offline); the keyboard walk-through (skip link, tab order, Play by
keyboard, menu) was done by hand in headless Chrome.

### Spec 39: tap a Hebrew word, and linear English

**Tap a word** (`WORD_MEANINGS_ENABLED=1`, off by default). With "Tap a word for its
meaning" ticked in the text toolbar (a new `words` text preference, saved like the
others), tapping a Hebrew word opens a small pop-up with the word's dictionary
form (the root, for a verb), transliteration, kind of word and short English
meanings, with a link to the verse on Sefaria. The learner's browser asks
`https://www.sefaria.org/api/words/<word>?lookup_ref=<Book.perek.verse>&never_split=1`
(the verse puts the right entry first; inflected forms such as ויכתב find their
verb) and keeps the answer in `sessionStorage`. Nothing goes through our server,
and the pages stay identical for everyone. The enforced CSP has no `connect-src`
and the report-only one already lists sefaria.org, so no CSP change was needed.
`web/static/web/js/lexicon.js` holds the parts that are plain functions (which word
was tapped, using the caret at the tap so the page's HTML is not changed; turning
Sefaria's answer into an entry from the "BDB Augmented Strong" dictionary, whose
meanings are short and plain, ignoring the long HTML dictionaries); the tests run
them with node on trimmed copies of real answers (`web/test_data/sefaria_words.json`)
and are skipped, and say so, when node is missing. `word-popup.js` builds the
pop-up with `textContent` only. Limits: pointer or touch only (a keyboard user has
no way to pick a word yet); the pop-up's labels are translated, the dictionary
text is English; the lexicon's licence (Open Scriptures' BDB-based Strong's data
via Sefaria) should be checked before switching it on (D-14).

**Linear English** (`LINEAR_ENGLISH_ENABLED=1` plus data, off by default). No free
linear translation exists (D-14), so none ships. When there is one, drop
`tssite/library/data/linear/<book>.json` (`{"<chapter>": {"<verse>": [[word index,
"gloss"], ...]}}`, indexes counting the space-separated words of the MAM verse; see
`tssite/library/linear.py`). Only a book with a file gets the "Linear English"
checkbox and the layout (each Hebrew word with its gloss under it; the Hebrew flows
right to left, the gloss stays left to right, blocks wrap at 390 px, words are
`he-text` so טעמים/vowel choices apply). A bad file, an unknown book or a missing
file means no linear English and no error. `LINEAR_ENGLISH_DIR` points elsewhere.

## Release 6: See it (week 6)

Specs 40-42 (the picture tables, importers and the See it panel) are described under
"See it" above (`tssite/images`, `web/views/images.py`). The rest of the week:

### Spec 44: a map of the places, and family charts

Both are off until their settings are on (`PLACES_MAP_ENABLED`,
`FAMILY_CHARTS_ENABLED`), and neither adds a script, a tile server or an outside host.

**Map.** `import_openbible_places <ancient.jsonl>` (`--dry-run` first) reads
OpenBible.info's Bible-Geocoding-Data (<https://github.com/openbibleinfo/Bible-Geocoding-Data>,
`data/ancient.jsonl`; **CC BY 4.0**, so the credit "Place data: OpenBible.info, CC BY 4.0"
with links to the source and the licence is on every map and is part of
`places_for_perek`'s result). It keeps the best identification of each place that has a
position and its verses in the Nevi'im and Ketuvim; the Torah and the New Testament are
skipped. OpenBible numbers verses as the English Bible does, so `to_hebrew` moves the
verses of Joel, Malachi, Jonah, Hosea, Shemuel, Melachim, Yeshayahu, Yirmeyahu,
Yechezkel, Daniel, Micha, Nachum, Iyov, Nechemya and Divrei HaYamim A to the Hebrew
numbers (Tehillim is left alone: a titled psalm can be off by a verse, the perek is
right). Running it again changes nothing.
`places_for_perek(sefer, perek)` returns the places OpenBible is at least 50% sure of
(score 500, `LIKELY`) as numbered dots on a server-drawn SVG with a hand-placed,
schematic outline of the coast, Kinneret, the Dead Sea and the Jordan (approximate:
it is a picture to orient by, not a survey), and lists the rest as "location
uncertain" in text. Every place is also in a numbered list, so the picture is never the
only way to read it. The class `tssite.images.landmap` does the drawing; the
data are `Place`/`PlaceMention` from spec 40.

**Family charts.** `tssite/library/data/families/<sefer>-<perek>.json` (a title and
`people`, each with `id`, `en`, `he`, `parents` and an optional `kind` of `wife` and
a `note`). `family_chart(sefer, perek)` checks the file (duplicate ids, unknown or
circular parents are refused), lays the tree out generation by generation
(parents centred over their children) and gives an SVG; a tree of more than
`MAX_SVG_LEAVES` (12) leaves comes back as an indented list instead, and the same
people are always in a collapsible list under the picture. Two charts ship: Ruth 4:18-22
(Peretz to David) and 2 Shemuel 3:2-5 (David's sons born in Hebron). To add one, add a
file; no code. Hebrew is in Hebrew script.

### Spec 45: 3D (Mishkan, Mikdash, models you can turn around)

Behind `THREE_D_ENABLED` (off). No migration.

**Links.** `seed_external_resources` adds Virtual Mishkan (AlHaTorah, David Rabinowitz),
bethhamikdach.com and Playtime613 (kids; not about the parasha, some paid) as `tool`
resources. They are *computed* by place, not curated rows: `three_d_parasha_links`
(Shemot: Terumah, Tetzaveh, Ki Tisa, Vayakhel, Pekudei; the Torah is shown by parasha,
so the link is a "Go further" block on the parasha page) and `three_d_links` (Melachim
Aleph 6-7, Yechezkel 40-48, in each perek's Go further tab). A resource whose
permission is set to "none" in the admin is never linked. Verified addresses:
alhatorah.org/Parashat_Terumah/VirtualMishkan (the older /Virtual_Mishkan is a 404),
bethhamikdach.com.

**Models.** A Sketchfab model is an `Image` of kind `3d-still` with `cdn_key` =
`sketchfab:<32-hex id>`, `source_url` = the model page, and `thumb_cdn_key` = a poster
still copied to our CDN at import. `import_3d <address or id> --use "Judges 6:11"`
reads Sketchfab's public Data API (no key), accepts CC0, CC BY and CC BY-SA only
(Sketchfab's standard and editorial licences and every NC/ND licence are refused, D-3;
the IAA's models need permission), and leaves the model pending for review. In See it
the model is a poster with "Turn it around · 3D", credit and licence; the viewer iframe
(`https://sketchfab.com/models/<id>/embed?dnt=1`) is created by `see-it.js` only when
the poster is tapped, so nothing is requested from sketchfab.com and no Sketchfab script
runs before that (checked in a browser, `screenshots/45-network-*`). A 3D picture with
a bad key is never shown. The report-only CSP lists `https://sketchfab.com` under
`frame-src`; the enforced policy does not change.

### Spec 43: picture suggestions and AI illustrations (plumbing only)

Behind `PICTURE_SUGGESTIONS_ENABLED` (off), which lets two staff commands run. No
migration (the tables are spec 40's). **Nothing here calls an AI service, and no AI
image is made by the site.** Decision D-27 (what an AI picture may show) is open.

**Suggestions** (`tssite/images/matching.py`, `suggest_images`). Four matchers write
`ImageSuggestion` rows and never publish: MARBLE links (from a small JSON file; the
conversion of MARBLE's own XML is not done), ACAI-style realia words (a pasuk that names a
word from the starter list gets the pictures already tied to that word; it matches by
consonant skeleton with one prefix letter, so it also proposes false friends such as
גּוַּת for גַּת, which is why a person confirms), OpenBible places that have a picture,
and an AI ranker behind the `Ranker` protocol (`rank`, `estimate`). No ranker ships. One is
used only if staff name it (`--ranker module:function`), it needs `--book`, `--chapter`
and `--limit N` (the most calls), prints its dollar estimate before the first call, and
refuses to run when `CI` is set. `propose` never offers a pair again once it was rejected
(by any matcher), nor a pair that already has a use. `--dry-run` counts only.

**Review** (`suggestions.py`, the admin "Image suggestions" list): bulk Confirm creates (or
confirms) an `ImageUse` for that pasuk; bulk Reject is remembered. Confirming does not
publish: the picture must also be approved. A suggestion for a sensitive picture can be
confirmed only by an Image reviewer, the rule for approving it (D-2).

**AI illustrations** (`ai_images.py`, `add_ai_image`): made elsewhere, recorded with the
prompt, tool and date (all required); kind `ai`, always sensitive (enforced in
`Image.save`), pending, so only an Image reviewer can approve one; shown after the real
photos with the badge "Illustration made with AI". `check_policy` flags a title, caption or
prompt that mentions the Mikdash and its vessels or a prophet or forefather for the rav
(`rav_flag_type` "ai-policy") as a safety net while D-27 is undecided; it is not the
policy. The upload reads PNG/JPEG sizes from the header (no image library is installed).

## Release 7: transcripts (Track B)

Specs 46 to 50, built in launch week as stacked draft PRs, all off by default.
The tables, the pilot import, search inside the classes and every flag are in
[docs/transcripts.md](transcripts.md). One migration, `0050_release_7_transcripts`
(Track B's range is 0050 to 0059).

## Known limitations

- After a recording is uploaded, the admin's transcoding step (Elastic
  Transcoder) does not work.
- Parasha Plus and Talmud masechet pages have no previous/next links.
- The Teachers list cards still show no short bio (the Gatsby page looked it up under the wrong name; a teacher's own page shows bio, links and what they teach, and shows nothing for what is empty).
- On Parasha Study, the "Entire Parasha" text tab is empty, and a part that
  starts mid-chapter is shown from verse 1 of that chapter.
- `?part=` is ignored on Tanach pages.
- A single server handles all traffic. A deploy replaces the container, so
  requests that miss the CloudFront cache see a few seconds of 502s.

## Typing

CI runs `mypy --strict` with the `django-stubs` plugin (configuration in
`pyproject.toml`) and ruff's `ANN` rules; `Any` is banned in our code
(`disallow_any_explicit`, `ANN401`). Libraries without type information
(`hdate`, `boto3`, `allauth`, `gunicorn`, `storages`) are listed under
`[[tool.mypy.overrides]]`; where our code touches one it declares a small
`Protocol` of the calls it makes instead of using `Any`.

Every JSON file the application reads is parsed once, at load time, by a
pydantic model: `web/schemas.py` for `web/data/`, `SkipDays` in
`tssite/holidays.py`. The models forbid unknown keys, so a typo in a data file
fails the tests rather than a page. Optional text fields default to `""` because
templates print them.

## Modules

One Django app (`tssite`) holds every model and the only migration history. It is
split into packages so people can work in parallel; `web` holds the pages.

```
tssite.urls
web | tssite.views | tssite.feeds          presentation: pages, /all, RSS/Atom/podcast
tssite.connector                           the MCP connector for AI tools (specs 53, 76)
tssite.ask                                 Ask (release 8): transcript passages, questions, answers, teacher questions
tssite.reminders                           the daily email reminder
tssite.progress                            each learner's positions, perakim learned, learning days, settings
tssite.schedules                           Schedule, SchedulePause, ScheduleFollow, tracks, holiday skip days
tssite.catalog | tssite.content            what the pages ask (Lesson objects) | perek summaries and daily posts
tssite.transcripts                         transcripts of the classes, word timings, pasuk markers, chapters, note sheets (docs/transcripts.md)
tssite.media | tssite.images               Recording, TeamimReading, the transcoder, media status and the link checks | the image library: Image, ImageUse, review rules, credit lines, the importer
tssite.library                             the structure: Corpus, BookGroup, Book, Unit, Part, Series, Sponsor; texts
tssite.people                              Teacher and how names are written
tssite.core | tssite.validators            shared helpers: CDN urls, page paths, upload paths
```

A package imports only from packages below it. Another package's code is
reached through its `api.py`; everything else in the package is private.
`tssite.models` is for Django and the migrations (it re-exports every model so
Django registers them, and keeps the names the old migrations import). `lint-imports` checks all of this in CI
(contracts in `pyproject.toml`); a failing contract names the offending import.

To add a model, put it in the owning package's `models.py`, export it from that
package's `api.py` and from `tssite/models/__init__.py`, and run
`makemigrations`. Text files for the library live in `tssite/library/data/` and
are parsed by `tssite/library/schemas.py`.

The content is stored in the normalized models (`Corpus` > `BookGroup` > `Book` >
`Unit` > `Part`, with `Series`, `Sponsor`, `Recording` and `TeamimReading`; see
[docs/design/data-model-and-boundaries.md](design/data-model-and-boundaries.md)).
The pages read them through `tssite.catalog` as `Lesson` objects; the admin edits
them directly. The original `Class`, `Teamim` and `TalmudStudy` models are gone
(migration 0038).
