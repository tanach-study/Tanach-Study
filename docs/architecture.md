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
| `/library/` | Every recording with filters for program, teacher and sefer (`?program=&teacher=&sefer=&page=`), 50 a page, newest-site order; the query is `tssite/catalog/library.py`, the page `web/views/library.py`. Cached like the other database pages |
| `/schedules/`, `/schedules/<id>/` | Schedules: a list, and a page for each with today's perek, a calendar and list, and its pauses (`web/views/schedules.py`). `/schedule/<id>` and `/schedules` redirect here |
| `/parasha-study/daily/` (`?calendar=israel`) | The daily parasha: today's part of this week's parasha, and the week (see [The daily parasha](#the-daily-parasha)) |
| `/tanach-study/...`, `/parasha-study/...`, `/mishna-study/parts/`, `/mishna-study/masechet/...`, `/parasha-plus-study/...`, `/talmud-study/parts/` and the pages under it, `/yerushalmi/`, `/teachers/...` | Public pages (`web/`) |
| `/`, `/about/`, `/signup/`, `/donate/`, `/contact/`, `/map/`, `/privacy/` (privacy policy) and `/terms/` (terms of use), and the program landing pages `/tanach-study/`, `/parasha-study/`, `/parasha-plus-study/`, `/mishna-study/`, `/tehillim-study/`, `/talmud-study/`, `/sefer-study/`, `/emunah-study/` | Marketing pages (`web/data/marketing/pages.json`) |
| `/emunah-study/...`, `/sefer-study-torah/...`, `/sefer-study-navi/...`, `/sefer-study-ketubim/...` | More marketing pages, kept at their Squarespace addresses |
| `/this-week/` | This week's parasha (from `hdate`, `tssite/schedules/weekly.py`), its haftara in the Sephardic (default), Ashkenazi or Chabad custom (`?tradition=`), and the parasha's classes (`web/views/this_week.py`) |
| `/accounts/...` | Sign in with Google and the account page (see [Accounts](#accounts)); off until configured |
| `/accounts/today/`, `/accounts/position/` | The learner's Today page, where the player reports its place (POST) and where the dock asks where to resume (GET `?recordings=1,2`) (`web/views/today.py`) |
| `/accounts/whoami/`, `/accounts/progress/`, `/accounts/progress/learned/` (and `.../undo/`) | JSON endpoints behind "Mark learned" on the perek page (`web/private_urls.py`) |
| `/robots.txt` | Crawler file: allows everything, the same on every host |
| `/manifest.webmanifest` | Web app manifest |

The Tanach perek page (`web/templates/web/tanach/perek.html`) shows breadcrumbs (Tanach Study › sefer › perek) and Previous/Next links. `catalog.perek_steps` makes the steps cross sefer boundaries: Next from a sefer's last perek is the first perek of the next sefer, and Previous from the first perek is the last of the previous one, labelled with the sefer's name (none at the ends of Nach). Use `div role="navigation"` for such bars, not `<nav>`, which Materialize paints as the red top bar.

### Daily perek summaries

The WhatsApp group posts a summary of each day's perek, written by Yeshivat Har
Etzion. They are stored as `PerekSummary` rows (`tssite/library/models.py`): one per
perek (`Unit`) and language (English or Hebrew), with the day it was posted, a link
to the full text, and a status. Staff enter them in the admin (Perek summaries) or
import a CSV as drafts with `manage.py import_summaries file.csv [--publish]`
(columns `date,sefer,perek,language,text,url`; `sefer` is the site's slug, e.g.
`yehoshua`). An import replaces a draft but never a published summary, and lists
the rows it skipped (unknown perek, language or date, a bad URL). The admin's
Publish and Back to draft actions change the status.

The perek page shows published summaries only, English first, in the summary slot
(`web/templates/web/tanach/perek/summary.html`, `perek-summary.css`): in the rail
under Teachers on a desktop, at the end of the Listen panel on a phone. Har Etzion,
a sister organisation, gave permission to show them in full without a credit line.
The page has the whole text: a first line that reads like the group's headings
("Yehoshua Chapter 1 | Title", followed by a blank line) is the summary's title; then
the first two paragraphs (the title counts as one), then the rest under a "Read
more" (`<details>`, no script), a Source link when the summary has one, and the day
it was posted. WhatsApp's `*bold*` and `_italic_` become HTML and web addresses
become links (new tab, `rel="noopener nofollow"`); everything else is escaped. A
Hebrew summary is `lang="he" dir="rtl"`. The rail scrolls on its own when the
summary makes it taller than the window. The page is a `db_page`, so a newly
published summary appears within `PAGE_CACHE_SECONDS`.

### The top menu

Every public page, in both layouts (`marketing/base.html` and `web/base.html`),
starts with the same header: the logo (home), six words and a Sign in button,
`web/templates/web/partials/top_menu.html`, styled by `web/css/top-menu.css` and
built by `web/views/menu.py` (through the `site_chrome` context processor).

| Item | Link | Current on |
|---|---|---|
| Today | `/` (the home page and its Today block) | `/`, `/schedules/` |
| Tanach | `/tanach-study/` | the Tanach pages, Sefer Study, Tehillim Study |
| Parasha | `/parasha-study/` | Parasha Study, Parasha Plus, `/this-week/` |
| Mishna | `/mishna-study/` | the Mishna pages |
| Daf | `/talmud-study/` | the Talmud pages, Yerushalmi |
| My Learning | `/accounts/today/` | `/accounts/` (only while Google sign-in is on) |
| Sign in (button, right end) | `/accounts/login/` | (only while Google sign-in is on) |

- **The same for everyone.** The menu depends only on the address and the
  settings: no `request.user`, no cookie. "My Learning" and "Sign in" are one
  link each for all visitors: `/accounts/today/` sends a visitor who is not signed
  in to sign in, then back, and `/accounts/login/` sends a signed-in one to their
  account page. `web/js/top-menu.js` (loaded only with the button) relabels the
  button "Account", linking to `/accounts/profile/`, when the `ts_signed_in` hint
  cookie is set; it requests nothing.
- **Current item.** `aria-current="page"` on the item that is this page,
  `aria-current="true"` on the item whose section the page is in; both are drawn
  teal and underlined. Pages outside the six (About, the Library, teachers)
  mark none.
- **Phones** (under 768 px): no hamburger; the logo and Sign in share the first
  row, and the six words sit on their own row under them, which scrolls sideways
  on a screen too narrow for it.
- **The footer** has the Library and the old menu's pages (About, Sign Up,
  Donate, Contact). There is no search box.
- The menu is a `div role="navigation" aria-label="Main"` inside a `<header>`,
  not a `<nav>`, which Materialize would paint as its red bar.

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
enclosure length is 0 (the database does not store sizes). The `itunes:owner` email is
`info@tanachstudy.com` for all three (Apple Podcasts Connect uses it to verify the owner). Like all feeds they are not cached by CloudFront.

Each of the four has its own channel `<description>` (also sent as `itunes:summary`): the
tagline, "Word by word. Pasuk by pasuk. מאל״ף ועד תי״ו.", a line about the program, and
"Free, as always, at tanachstudy.com." They are the `*_DESCRIPTION` constants in
`tssite/feeds/podcast.py`; the Tanach podcast sets its own, so the plain RSS and Atom
Nach feeds keep their older text. Apple Podcasts and Spotify pick up a change at their
next refresh of the feed.

### Podcast covers and social images

Every brand file on the CDN is under `assets/brand/v<n>/`: the logo package's files in
its own folder names (`svg/`, `favicons/`, `divisions/`, `social/`) and the podcast
covers in `podcast/`. Each podcast feed's `itunes:image` is a 3000x3000 JPEG at
`assets/brand/v1/podcast/<feed slug>-cover.jpg`, listed in `tssite/feeds/covers.py`.
Podcast apps cache artwork by URL, so a new design goes under a new version prefix (in
`covers.py` and `BRAND_PREFIX` in `scripts/brand/templates.mjs` together), never as a
replacement file under the old name.

`scripts/brand/generate.mjs` makes the covers from the brand guide's logo package
(the program icon's tav on a full-bleed ground of the program accent, the name in
Manrope Bold below it), plus the YouTube thumbnail (1280x720) and WhatsApp daily
card (1080x1080) templates, by rendering HTML in Playwright's Chromium with the
brand fonts from Google Fonts. It writes them with a `manifest.json` of where each
goes; the covers are uploaded to the CDN by hand. The logo package is not in the
repository, and neither are the images. The script's header says how to run it,
and `web/jstests/brand-templates.test.js` checks that its cover paths match
`covers.py`. Avatars, the YouTube banner and the Facebook cover are used as the
package supplies them, and the script copies them to `assets/brand/v1/social/` in its output.

## Schedules and holidays

The proposed rework (lessons, inclusive pauses, per-learner pace, a fixed release clock) is
specified in [design/schedule-model.md](design/schedule-model.md); what follows is
how it works today.

`Schedule.get_classes` gives each learning day `Schedule.pace` classes (1 by default; 2 is
"Daily Tanach", the WhatsApp group's pace, set in the admin) and skips the days its rules
skip. A schedule's rules are options on the schedule, set in the admin: `calendar`
(`diaspora`, the default, or `israel`, which keeps one day of yom tov where the diaspora
keeps two) and `skip_days`, the types of day with no class, one entry each: `shabbat`,
`rosh_hashanah`, `yom_kippur`, `sukkot`, `hol_hamoed_sukkot`, `shemini_atzeret`,
`simhat_torah`, `purim`, `pesah`, `hol_hamoed_pesah`, `shavuot`, `tisha_bav`
(`holidays.DAY_TYPES`). The default is every schedule's behaviour so far: Shabbat, yom tov,
Purim and Tisha B'Av, not Hol HaMoed. In the admin each type is a tick box, and "Also skip
all of" ticks a group at once (yom tov; hol hamoed). `skip_days` is a comma-separated
string so its database default is a plain value, and the previous version's code can still
insert a schedule. They are read as `Schedule.skip_rules` (`holidays.SkipRules`). A class is one part: a perek split into parts takes a day per part and
an introduction is a day. A part with several recordings counts once, as the one with the
lowest series sequence, then the lowest id (`catalog.schedule_lessons`). The schedule's day
rolls over at 05:00 New York time without daylight saving, i.e. 09:00 UTC all year
(`holidays.schedule_today`). A pause is checked on save (not before the schedule starts, not
ending before it starts, no overlap) and goes with its schedule when that is deleted. The holiday
dates, one list per calendar, are in `tssite/schedules/data/skip_days.json` (2020 to
2036), read once per process by `tssite/schedules/holidays.py`; asking `hdate` per day took about 10 ms each and made a
long-running schedule take seconds. Dates outside the file fall back to `hdate`.
A test fails a year before the file runs out: raise `LAST_YEAR` in
`tssite/schedules/holidays.py`, run `manage.py generate_skip_days`, and commit the result.

The daily parasha (below) always skips the default types, on the calendar of its page.

## The daily parasha

`/parasha-study/daily/` shows one part of this week's parasha a day. It is a
calendar-driven schedule: a pure function of the date and the calendar
(`tssite/schedules/parasha.py`, `daily_plan`), with no start date, pace or pauses and
nothing stored.

A Diaspora / Israel switch (a radio group) picks the calendar. Both calendars are in
the page; `?calendar=israel` (anything else is the diaspora's, with no redirect) only
sets which one shows first, and `web/static/web/js/daily-parasha.js` shows the other
without a request and keeps `?calendar=` in the address with `history.replaceState`.
Nothing is stored (no cookie, no localStorage), and without JavaScript the switch is a
plain form that reloads the page with the query. CloudFront keys each query string
separately, so each variant is cached on its own. Remembering the choice is a profile setting, ticket
#570.

- The week runs Sunday to Friday; day k is Part k of the six-part Parasha Study
  recording of the parasha read that Shabbat. Shabbat is for review: all six parts.
- A double parasha is two parts a day (Part k of both), and 12 on Shabbat.
- A week whose Shabbat is yom tov or chol hamoed has no parasha: it rests, and the page shows no list of days. A weekday
  yom tov rests that day ("catch up on Shabbat"), and Israel, with one day of yom tov,
  learns on the second day the diaspora rests.
- The plan names *units* (`PartRef`: sefer, parasha, part number), never recordings.
  The page finds the recording (`torah.daily_parts`: the first series, one recording
  a part, so a second teacher or series never adds a day). A part with no recording
  shows the aliyot to read instead (`Week.aliyot_for`: 1+2, 3, 4, 5, 6, 7).
- A day's class is released at 05:00 New York time **without** daylight saving: a
  fixed UTC-4 offset, so 09:00 UTC all year, for everyone. The calendar (diaspora or
  Israel) is chosen by the page, not by the offset. Per-user time zones are not built
  yet (default UTC-4 until a user setting exists). Both pages are `db_page`s, so
  CloudFront may show yesterday's page for up to five minutes after the release.
- Each Shabbat's reading is in `tssite/schedules/data/parasha_weeks.json` (2020 to
  2036, both calendars), written by `manage.py generate_parasha_weeks` from
  [Hebcal](https://www.hebcal.com/) (CC BY 4.0; the daily pages carry no credit of their own). It is the only
  thing that calls Hebcal (through `tssite/management/commands/_hebcal.py`, which lives
  beside the command and is not part of `tssite.schedules`); the site reads the file. A test fails a year before it runs
  out: raise `LAST_YEAR` in `parasha.py`, run the command and commit the file.

## Staff admin (`/admin/`)

Staff upload audio on a **Recording** (the file goes to S3 under a path built from
the part, series and teacher, so the form requires a teacher with the audio).
The recording list filters by audio (has/none), corpus, series and teacher, has a
date drill-down and searches teacher names. **Teachers** list their recording
counts and are searchable (the recording form's teacher field autocompletes from
them). **Schedules** list start date and pause count, with pauses edited inline.
No migration: this is admin configuration only (`tssite/admin.py`,
`tssite/test_admin.py`).

## Public pages (`web/`)

- The schedule pages are cached like the other database pages. Schedules belong
  to nobody yet, so every visitor sees the same page. The "Add a pause" and "New
  schedule" forms are only shown: their submit buttons are disabled until login
  exists. Once schedules are per user, serve these pages uncached (do not wrap
  them in `db_page`).

- Pages are rendered on the server from the database (`web/catalog.py` groups
  and orders the classes) and from the JSON files in `web/data/` (the Tanach and
  Mishna text, part lists). There is no client-side data fetching; a small
  `site.js` handles the tabs, language selector and player.
  Nothing autoplays: no template sets `autoplay`, audio is `preload="none"`, the video iframes do not
  grant `autoplay`, and `site.js` strips one if it ever appears (a test guards the templates).
- Each page picks one of the program themes in `web/programs.py` (Tanach,
  Mishna, Parasha, Parasha Plus, Talmud); the default theme is Tanach. Their
  colours come from the one program mapping (see [Program colours](#program-colours)).
- The Tanach perek page (`web/templates/web/tanach/perek.html`, `perek.css`, `perek.js`) shows everything for a perek in one place: the text on the left, with Further reading under it, and on the right a rail that stays in view however long the perek is (`position: sticky`; it scrolls on its own when taller than the window, and stops above the player dock). The rail holds the media: the classes and the teamim reading, and the video, with a Listen / Watch switch when the perek has one (it opens on Listen). Playing the video pauses the class and playing a class pauses the video (`media-exclusive.js`, through YouTube's embed messages, `enablejsapi=1`; it presses the dock's own pause button so the dock records the pause). Above 992 px the page is wider than Materialize's 70% container (92%, at most 1240 px) and the rail is 320 to 390 px wide; then Teachers (everyone who taught or read the perek, once each, with what they did, linked to their page when they have one) and the summary. At 992 px and below it shows one panel at a time, Listen first, switched by Listen/Read tabs, plus a Watch tab when the perek has a video (`#listen`, `#read`, `#watch` deep links, which also set the rail's switch). Without script every panel shows, stacked. The text (`web/tanach/_perek_text.html`, `perek-text.css`) is in Hebrew, Hebrew/English or English, laid out **pasuk by pasuk** (each pasuk on its own line, its number in a gutter; Hebrew/English as rows with the English on the left and the Hebrew on the right, the Hebrew above on a phone) or as the **whole perek** (running text with small numbers inline; Hebrew/English shows the Hebrew and then the English). Each language is in the page once: the section carries `data-language` (set by the language buttons in `site.js`) and `data-text-layout` (set by `text-prefs.js` from the toolbar's Layout switch), and CSS does the rest. Every pasuk has `data-pasuk="<n>"` for features that point at one. The layout is saved with the ניקוד and טעמים choices in `ts.text`; without script the page shows the Hebrew pasuk by pasuk. The text has no petucha/setuma marks yet (the import strips them), so the whole perek is one paragraph.
  Each extra section is a partial in `web/templates/web/tanach/perek/` and draws nothing without content, so the page never shows an empty box: the video comes from the recordings' `video_url` (a YouTube address embeds lazily, never autoplaying; any other `https` address is a link), while the summary (`summaries`, a list of `PerekSummary`) and further reading (`further_reading`, a list of `FurtherReading`) have no source yet and are empty lists in `web/views/tanach.py` until one is wired in (`web/views/perek_sections.py` holds the types). A learner's notes go in the hidden `data-perek-notes` slot, which stays empty in the cached page for a signed-in learner's script to fill.
- Teacher URLs are built by one function (`web/people.py`), used everywhere.
- The marketing pages (home, About, the program landings and so on) are entries in
  `web/data/marketing/pages.json`: a title and a list of content blocks, drawn by
  `web/templates/marketing/page.html` with its own stylesheet (`marketing.css`).
  Their images are on the CDN under `assets/marketing/`.
- The home page has a `today` block (`web/views/home_today.py`,
  `marketing/today.html`): the date, today's two perakim (the daily Tanach from
  `daily_plan`, the same plan as the signed-in Today page, with the same New York
  day released at 05:00) and a "Start today's learning" button. With no class
  today (Shabbat, a holiday, before the start date) it shows the reason and a
  "Start learning" link. It is the same for every visitor. Because it reads the
  database, a marketing page that contains this block is cached with `db_page`
  (5 minutes), not `static_page`.
- Each of the eight program landings (`/tanach-study/`, `/parasha-study/`,
  `/parasha-plus-study/`, `/tehillim-study/`, `/mishna-study/`, `/talmud-study/`,
  `/sefer-study/`, `/emunah-study/`) opens with a `landing` block
  (`LandingBlock` in `web/schemas.py`, `marketing/landing.html`, `landing.css`,
  filled by `web/views/landing.py`): the program's lockup and accent band, a
  one-line tagline, a card with the class to start with and one Start button, and
  the Apple Podcasts and Spotify links. The block's `today` says where the class
  comes from: `tanach` (today's perakim of the daily Tanach), `tehillim` (today's
  perek when the daily Tanach is in Tehillim), `parasha` (today's part of the
  daily parasha), `parasha-plus` (this week's parasha in each Parasha Plus track),
  `latest` (the program's newest dated class; Mishna and Talmud) or `none` (Sefer
  and Emunah Study). With no class to show, or with `none`, the card says "Start
  here" and the button goes to the block's `start` link. The day is the home
  page's (New York, released at 05:00). A landing whose `today` is not `none`
  reads the database, so its page is a `db_page`; the others are `static_page`.
  The Talmud masechet list that used to be at `/talmud-study/` is at
  `/talmud-study/parts/`, as Mishna's is at `/mishna-study/parts/`.
- **Outside links.** The marketing pages link outside the site only to the
  podcast shows (Apple Podcasts, Spotify), the WhatsApp groups (`/signup/`,
  `/mishna-study/`), Donorbox (`/donate/`), Creative Commons and Sefaria
  (`/terms/`), the haTanakh map (`/map/`), YouTube and tanachstudy.com.
  `OutsideLinkTests` in `web/test_landing.py` fails on any other host in
  `pages.json`; to link a new site, add it to that list on purpose.

### The brand

The brand follows the brand guide (`docs/design/brand-guide.md` and its PDF). It
lives in one place, and both base templates (`web/base.html` for the study pages,
`marketing/base.html`) use it the same way:

- `web/static/web/css/brand.css` holds the design tokens as CSS custom
  properties: the guide's palette (`--ts-teal`, `--ts-ink`, `--ts-cream`,
  `--ts-gold`, `--ts-spark`, `--ts-bright-teal`, `--ts-card`, `--ts-charcoal`,
  `--ts-night`, `--ts-dark-card`, `--ts-line`), what each is for (`--ts-primary`,
  `--ts-surface`, `--ts-text`, `--ts-heading`, ...), and the font families
  (Source Sans 3 for body, Poppins SemiBold for headings and buttons, Manrope for
  big numbers, Heebo for Hebrew in the interface, Frank Ruhl Libre for pesukim).
  It loads before every other stylesheet, and the others use the variables, never
  their own copies of the values (a test guards this; the perek page's `perek.css` and `perek-text.css`, the icon font
  and Materialize are left out of it). It also sets any `lang="he"` text in Heebo
  at 1.25 times the size of the English beside it.
- Program colours: `--ts-program-tanach`, `--ts-program-mishna` and so on are the
  guide's program accents. `--ts-program` and `--ts-program-rgb` are the colour of
  the program a page or element belongs to; both default to the primary colour.
- `web/brand.py` holds what HTML and the manifest need outside CSS: the theme
  colour (teal), the manifest background (cream), the one Google Fonts
  stylesheet, the logo and the favicons and app icons. The `site_chrome` context
  processor gives it to every template as `brand`.
- `web/partials/brand_head.html` is the brand's part of `<head>` (theme colour,
  favicons, manifest link, fonts, `brand.css`), and `web/partials/logo.html` is
  the header logo; both base templates include them.
- The logos, favicons and app icons are the brand's logo package files,
  unchanged, on the CDN under `assets/brand/v1/` (`web/brand.py` names each one).
  The header shows the horizontal logo without Hebrew, 52 px tall (40 px on a
  phone); the footers the horizontal logo with Hebrew for dark grounds; the home
  page the primary logo (horizontal with Hebrew), through a marketing `program`
  block with `"brand_logo": true`. A new version of the package goes in a new
  directory (`v2/`), so the CDN never serves an old file under the same name.

### The player dock

`web/static/web/js/dock.js` plays every recording in one `<audio>` that lives in the
dock (`web/partials/dock.html`), which every page of both layouts renders.
Navigations are normal page loads; the dock restores itself on each one.

- **Always in the dock.** A page's own player is never shown. Each `<audio>` stays
  in the page (it holds the recording's address and `data-title` / `data-teacher`;
  the title names the class itself, from the player's `dock_title` when a page has
  several classes, such as "Haftara: Parashat Vaera" or "Parashat Vaera, Part 2",
  else the page title; it is still the player when there is no script; `dock-boot.js` in `<head>` sets
  `html.ts-dock-on`, which hides it) and is followed by a play button with the
  recording's length, read from its metadata without playing it. Pressing the button
  starts the recording in the dock (it resumes it if it is already docked). While
  that recording is playing the button is disabled, looks flat and muted (no
  shadows), has `aria-pressed="true"` and the tooltip "Playing"; pausing is done in
  the dock only. A teamim reading has `data-kind="reading"`: it plays in the dock
  but does not move on when it ends.
- **One stored record.** `web/static/web/js/dock-store.js` keeps what the dock
  holds as a single record under the single `localStorage` key `ts.dock`, always
  overwritten (never a list, never a key per recording): version, recording
  address, title, teacher, recording id, page and next-perek paths, position,
  playing, a one-time `advance` flag, the writing tab's id and the time. Every
  read validates it (exactly those fields, version 1, `http(s)` address, same-site
  paths only, plausible position, not older than a day, not from the future) and
  deletes it if it is not valid; every write is validated too. It is removed when
  the dock is closed or a recording ends with nothing after it. The module is plain
  JavaScript so `node --test web/jstests/*.test.js` runs its tests (CI does too).
- **Restoring.** On each page `dock.js` reads the record and shows the same
  recording at the same place. If it was playing in this tab (the tab id is kept in
  `sessionStorage`) within the last 20 seconds, it carries on; if the browser
  refuses to start sound without a press, the dock stays ready to resume (E4:
  nothing is forced). A record written by another tab is shown paused.
- **Several tabs.** The record is shared. A tab writes it only after something the
  visitor did there (play, pause, seek, skip) or while it is the one playing; when
  another tab writes it, a tab that was playing pauses and shows what the other tab
  is playing (the `storage` event; last writer wins). A tab that only shows another
  tab's recording never overwrites it.
- **Moving on.** When a recording ends, the next part of the same perek plays. After
  the last part, if the visitor is still on that perek's page, the dock opens the
  next perek (the page's `rel="next"` link, set by the Tanach perek page only): the
  record carries `advance` and the next page starts its first recording. Anywhere
  else, or with no next perek, the record is cleared.
- **Skip and speed.** The dock has back and forward 15 seconds and a speed selector
  (0.5x to 2x). `web/static/web/js/dock-prefs.js` keeps the speed apart from `ts.dock`:
  it is a preference under its own `localStorage` key `ts.speed` (one of the offered
  speeds, validated on every read, deleted if not), applied to every recording
  including the next part.
- **Download.** Every recording can be downloaded: a Download link beside each
  card's play button, and one in the dock for the recording it holds. The file is on
  the CDN (another origin), where browsers ignore `download`, so each link adds
  `?dl=true` to the file's address. A CloudFront Function on the CDN
  (`infra/files/cdn_download.js`, tested by `web/jstests/cdn-download.test.js`)
  answers such a request with `Content-Disposition: attachment`, so the browser
  saves the file under its own name (`yehoshua-1.mp3`). The query string is not part of the CDN's cache key,
  so the download comes from the same cached copy. Without the function, the link
  opens the file in a new tab (`target="_blank"`), where the browser offers to save
  it. Without script, the native player's menu still offers it.
- **Scripts.** Both base templates load the dock's scripts from one partial,
  `web/partials/dock_scripts.html`, in order: `private.js`, `position.js`,
  `dock-store.js`, `dock-prefs.js`, `dock-resume.js`, `dock.js`.
- **Reporting the place.** The dock's audio carries `data-recording`, so
  `position.js` (on every page with the dock) reports a signed-in learner's place
  in the docked recording to `/accounts/position/`: every 15 seconds while playing
  (the first a period after play starts), on pause, at the end, after a seek while
  paused, and when the page is hidden or closed. The server keeps one
  `RecordingPosition` per learner and recording; a place in the last 5% or 20
  seconds, or in the first 10 seconds (Start over), removes it. Signed out, no
  request is made (`private.js`).
- **Resuming on any device.** For a signed-in learner `dock.js` asks
  `GET /accounts/position/?recordings=...` about the page's recordings and the one
  it holds, when the page loads and whenever the page is shown again while the dock
  is paused. The answer carries the server's clock (`now`) and each place's
  `updated`, so the dock compares ages, not clocks. The rules
  (`web/static/web/js/dock-resume.js`, tested under `web/jstests/`):
  - a recording that is not in the dock (a play button, the next part, the next
    perek, the Today page's Continue card) starts at the saved place; if the
    answer comes after play was pressed, the dock jumps there as long as the
    learner has not moved the playhead and is still in the first 15 seconds;
  - the recording the dock holds keeps this device's place unless the server's is
    newer by more than 3 seconds and at least 3 seconds away; it is then moved
    there (while paused only; a playing dock is always the newest place).
  The dock then says "Picked up at 14:32, where you stopped" with **Start over**.
  A paused record that has not changed is not rewritten when a page is left, so its
  time stays the time of the last real change. If the server has no place (never
  saved, finished, or started over elsewhere) the device keeps its own. Signed
  out, resuming is per device only, as before.

## Hebrew text: ניקוד and טעמים

The Tanakh text is copied into the repository from Sefaria's public export, never
fetched at runtime: the Hebrew is "Miqra according to the Masorah" (nikud and
te'amim, CC BY-SA 4.0) and the English is JPS 1917 (public domain), in
`tssite/library/data/tanach/`. `sources.json` there records every file's Sefaria
version, licence, source address, export commit and import date, and
`tanach/README.md` describes what the import changes and how to rerun it
(`manage.py import_sefaria_text`). The files are parsed by pydantic models in
`tssite/library/schemas.py`. The footer credits both texts.

Pages are cached and the same for everyone, so they carry both sets of marks;
`web/static/web/js/text-prefs.js` removes the ones the reader switched off
(default: ניקוד on, טעמים off; saved in `localStorage` key `ts.text`, with the perek page's layout, `pasuk` or `perek`; each field is validated on read and a bad one falls back to its default). Hebrew in
templates goes in `<span class="he-text">`. Mishna text is unchanged.

## Haftarot

`web/data/haftarot.json` holds each Shabbat's haftara in the Ashkenazi, Sephardic
and Chabad customs, by date (2026 to 2036, diaspora). It is generated by
`scripts/generate_haftarot.mjs`, which runs Hebcal's `@hebcal/leyning` (BSD-2-Clause;
its `@hebcal/core` dependency is GPL-2.0-or-later, so only the computed verse
references are copied, never package code) and writes the file with a source record
(package versions, import date). The licence text is `web/data/HEBCAL-LICENSE.txt`,
and the page credits Hebcal. Nothing in the app depends on Hebcal or the script at
runtime. To extend the range or pick up corrections, install the package into an
empty folder outside the repository, run the script (usage is in its header) and
commit the result. The lookup is by date, so special Shabbatot (Shekalim, Zachor,
Chanukah and so on) and double parashot are exact; a Shabbat outside the file shows
no haftara. `sephardic` and `chabad` repeat the Ashkenazi reading where Hebcal lists
no difference.

`/this-week/` takes `?tradition=sephardic|ashkenazi|chabad`; a missing or unknown
value shows the Sephardic default. CloudFront keys its cache on the whole query
string, so each tradition is its own cached page (the page is a `db_page`, sets no
cookie and does not vary on one).

## Caching

Views are wrapped with `cache_control` helpers in `web/urls.py`:

| Kind | CloudFront (`s-maxage`) | Browser (`max-age`) | Setting |
|---|---|---|---|
| Pages built only from JSON files (`static_page`) | 30 minutes | 60 seconds | `STATIC_PAGE_CACHE_SECONDS` |
| Pages that read the database (`db_page`) | 5 minutes | 60 seconds | `PAGE_CACHE_SECONDS` |
| Admin, feeds, `/all`, `/accounts/`, errors | not cached | | |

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

## Program colours

The site has eight programs, each with an accent colour from the brand guide
(`docs/design/brand-guide.md`, "Programs"): Tanach Study `#00748D`, Sefer Study
`#2E6DB4`, Parasha Study and Parasha Plus `#2E6B4F`, Mishna Study `#A4343A`, Talmud
Study `#B8741A`, Tehillim Study `#6B3A8C` and Emunah Study `#C9554F`.

- **One mapping.** `BRAND` in `web/programs.py` holds each program's slug, name, Hebrew
  name, accent, lighter accent for dark backgrounds (from the logo package's on-dark
  lockups) and logo. The slugs are the library's
  program keys (`tanach`, `parasha`, `parasha-plus`, `mishna`, `talmud`) plus `sefer`,
  `tehillim` and `emunah`. `web/static/web/css/programs.css` repeats the values as CSS
  custom properties, and `web/test_programs.py` fails if the two differ or if an
  accent no longer matches the guide's contrast table.
- **Two colours a program.** `--program-<slug>` is the accent: for the tile, borders,
  dots and large type (the guide: "never body text"). `--program-<slug>-safe` is for
  normal-size text and for filled controls with white or cream text, and must pass
  WCAG AA (4.5:1 against cream, card cream and white). Six programs use their accent.
  Talmud (3.3:1) and Emunah (3.7:1) use a darker shade of the same hue (OKLCH hue
  kept, lightness lowered just past 4.5:1 with cream): Talmud `#995E07` (4.6:1 with
  cream, 5.3:1 with white) and Emunah `#B84541` (4.6:1 and 5.3:1).
- **How a page uses it.** The class `.program-<slug>` sets `--program`,
  `--program-safe` and `--program-rgb` (for `rgba()` tints) for everything inside it;
  without one they are Tanach Study's. The study pages put it on `<body>` from the
  theme `render_page` passes (`get_program`). The accents in `programs.css` are
  `brand.css`'s `--ts-program-<slug>` tokens, and `.program-<slug>` also sets `brand.css`'s
  `--ts-program` and `--ts-program-rgb`.
  The program colour marks what belongs to a program: the logos, the dots beside a
  program's name (library chips and rows), its parts and buttons (below), the part
  tabs' text and tint (the `-text` classes: `tsblue-text`, `msred-text`, `psgreen-text`, `psplusgreen-text`,
  `talmudgold-text`) and the Audio/Video tabs. On the marketing pages a `program` block
  names its program (`"program": "mishna"`, checked against the mapping when
  `pages.json` loads).
- **Two kinds of button.** A control that belongs to a program takes its colour on
  that program's pages: the selected part, the parts buttons and the active library
  chip use the program classes (`tsblue`, `msred`, `psgreen`,
  `psplusgreen`, `talmudgold`, each `--program-<slug>-safe`) or `--program-safe`.
  Buttons that belong to no program share one colour, `brand.css`'s `--ts-action`
  (`#12343F`, a dark navy-teal: 11.6:1 with cream text, and cool against the warm ink):
  Materialize's `.btn` (Show, and the Hebrew / Hebrew-English / English switch), the
  marketing `.button` (Sign Up, Learn ...), Play and Download, the ניקוד / טעמים
  switches and the pasuk / perek layout switch on the text, the schedule buttons and
  toggles, Mark learned and Sign in. A test checks
  each of these, and fails if one of them is coloured by program.
- **Logos.** Each program's lockup is the logo package's (v1.0) unchanged, on the CDN
  under `assets/brand/v1/divisions/<program>/` (`Program.logo`: the horizontal lockup for
  light backgrounds, "a Tanach Study program" under the name; Tanach Study's has no
  such line). A marketing `program` block with no `image` of its own shows it, with
  the name and Hebrew name as its alt text. The files are not in the repository or
  the image; upload the package's `divisions/` folder there before a change that
  uses a new one. The lockups share a tile and a height (200 units) but not a width
  (846 to 984 units), so they are drawn at one height in boxes of one width with the
  tile at the left (`img.lockup` in `marketing.css`: 64 px, 52 px on a phone); every
  tile is then the same size and in the same place.
- To add a program, add it to `BRAND` and its lines to `programs.css`; the tests say
  what is missing.

## Content dump

`manage.py export_content` (`tssite/content_export.py`) wraps `dumpdata` over an
allowlist of content models and writes a gzipped JSON fixture; it never includes users,
sessions, allauth data or anything a learner did (see `EXCLUDED_MODELS`). With `--upload`
it puts the file in the `dev.tanachstudy.com` bucket under `db-dumps/`. It records how it went in `CONTENT_EXPORT_STATE_DIR` (set on the server only), which a
Datadog Agent check turns into an age metric. A systemd timer on
the server runs it daily; see [../infra/README.md](../infra/README.md#daily-content-dump).

- One-off dump now, on the server: `sudo docker exec tanach-study python manage.py
  export_content --upload`. Anywhere: `manage.py export_content --output dump.json.gz`.
- Load a dump locally: `aws s3 cp s3://dev.tanachstudy.com/db-dumps/latest.json.gz .`
  (needs the `tanach-study-dump-read` policy), then, on a migrated empty database,
  `CI=true SECRET_KEY=dev uv run python manage.py loaddata latest.json.gz`
  (`loaddata` reads `.gz` directly). Primary keys are kept, so load into an empty database.
- Add a model: put it in `CONTENT_MODELS` or `EXCLUDED_MODELS`; a test fails until you do.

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

Optional: `DB_CONN_MAX_AGE` (default 60 seconds), `CDN_BASE_URL`,
`PAGE_CACHE_SECONDS`, `STATIC_PAGE_CACHE_SECONDS`,
`BROWSER_CACHE_SECONDS`, `DEBUG`. The server has no AWS access keys; it uses its
instance role.

## Accounts

Visitors can sign in with Google to get an account page (name, email and profile
picture). It is [django-allauth](https://docs.allauth.org/) with the Google
provider only: no passwords, no local sign-up, no other providers. `/admin/`
keeps its own username and password login.

- **Off until configured.** Without `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`
  every `/accounts/` URL is a 404 and the header has no "My Learning" and no
  "Sign in". The tables
  (`account_*`, `socialaccount_*`) exist either way, so the schema never differs
  between environments.
- **One hostname.** `web.middleware.AccountsMiddleware` redirects `/accounts/` on
  every hostname but `ACCOUNTS_HOST` to that one. It is the only redirect URI
  registered with Google, and the session cookie stays on it. Set it in
  production.
- **Never cached.** Every `/accounts/` response is `no-store, private` and
  `noindex`. The public pages are cached and shared by CloudFront, so they must be
  the same for everyone: the header shows the same "Sign in" and "My Learning" links to all
  visitors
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
- **Mark a perek learned.** A signed-in learner sees a "Mark learned" pill on the
  perek page. The page is cached and the same for everyone: the pill is in the
  HTML but `hidden`, and `learned.js` shows it only when the `ts_signed_in` hint
  cookie is present (set and cleared by `AccountsMiddleware` on `/accounts/`
  responses; no secret in it). The script then asks `/accounts/progress/` how many
  times the learner learned this perek and posts to `/accounts/progress/learned/`
  (or `.../undo/`, which takes back the latest). Each mark is a row in
  `tssite.progress.UnitCompletion` (append-only, so the row count is "learned
  N times"; every part of a perek counts toward the same perek) and adds to that
  day's `LearningDay`. Visitors who are not signed in cause no request. The
  endpoints live in `web/private_urls.py`, answer 401 JSON to signed-out callers
  and are never cached.
- The templates are in `web/templates/account/`, `socialaccount/`, `accounts/` and
  `allauth/layouts/`; the last makes any allauth page we did not override use the
  site layout.

### Today page

`/accounts/today/` (where sign-in now lands) shows the learner a "continue where you
stopped" card, today's two perakim and this week's parasha (`web/views/today.py`). It
is under `/accounts/`, so it is `no-store, private` and CloudFront never caches it
(`web/test_today.py` checks the headers).

- **Continue card:** `tssite.progress.RecordingPosition` keeps one row per learner and
  recording. `web/static/web/js/position.js` on the perek pages posts
  `{recording, position, duration}` through `tsPrivate` to `/accounts/position/` every
  15 seconds and on pause (no request at all unless signed in). A recording that is
  95% heard or has under 20 seconds left is forgotten.
- **Two perakim a day:** `tssite/schedules/daily.py`. From `DAILY_TANACH_START` (2026-10-03,
  Shemini Atzeret and Simhat Torah in Israel) every day brings the next two perakim of
  Neviim and Ketuvim, in order, as one list across the sefarim. It follows the Shnayim
  Layom Program's annual study calendar 5787: Shabbat, yom tov and Purim are study days
  and only Tisha B'Av has none (`DAILY_RULES`, a `SkipRules` with the Israel calendar and only `tisha_bav` skipped).
  After Divrei HaYamim Bet 35-36 (2027-10-09) there is no class until the next Simhat
  Torah (2027-10-23), when it begins again at Yehoshua 1-2, as the calendar does; a
  later cycle runs the same way from its own Simhat Torah, but only 5787 has been
  checked against a calendar. `tssite/test_schedule_rules.py` checks all 386 days of the
  calendar, 2026-10-03 to 2027-10-23, against `tssite/testdata/shnayim_layom_5787.json`.
  The same for every learner.
- **This week's parasha:** `tssite/schedules/weekly.py`, from `hdate` (diaspora
  calendar); a holiday Shabbat has none.
- **The day:** until learners have a time zone setting, a fixed UTC-4 (no daylight
  saving) and a new day at 05:00 there (09:00 UTC).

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

## Media inventory

`manage.py inventory_media` counts the library's media afresh (read-only; it
writes nothing to the database or S3). Run it when you need current numbers
rather than the November audit's.

- **Unlabeled MP3s**: recordings with an MP3 (`audio` or `audio_url`) that are not
  labeled as a class: no teacher (or the placeholder teacher "Testing") or no date.
  The summary splits them by what is missing.
- **Unused MP3s**: `.mp3` keys in the bucket that no `Recording.audio`,
  `Recording.audio_url` or `TeamimReading.audio` points to. This needs the
  bucket's keys: `--bucket-keys FILE` (one key per line, or `aws s3 ls
  --recursive` output) or `--s3` (lists the bucket with the app's AWS
  credentials). Only keys under `--prefix` (default `archives/`) are counted.
- **YouTube videos**: the channel's videos (the audit counted 2,120). Give their
  ids with `--channel-videos FILE` (ids, addresses, or `yt-dlp --flat-playlist -j`
  lines); each is *linked* when a recording's `video_url` points to it, so a page
  can show it, or *not linked to any class*. The summary also counts the
  recordings' own video addresses (distinct ids, shared, unparseable, non-YouTube).

`--format json` prints everything; `--list unlabeled|unused|youtube|unlinked-youtube` prints that
list as CSV. The code is `tssite/media/inventory.py`.

### YouTube playlists and tracks

The channel (`UC0b52aDc7f8VTtxT-Ktfb6Q`) has 62 playlists. Each is mapped to a
site track in `tssite/media/data/youtube_playlists.json`, parsed by
`PlaylistMap` in `tssite/media/playlists.py` (unknown keys, corpora and
duplicate ids fail at load and in the tests). An entry is:

- `mapped`: one track, as `corpus`, `group` (the seder, or the Parasha Plus
  track such as `rashi`), `book` (the masechet or sefer, empty when the playlist
  spans the group), and `series` and `teacher` where they tell tracks apart.
  `part_of` names a playlist this one is a section of (Jesse Salem's Perek Helek
  introduction sits inside his Sanhedrin playlist): a video in both goes to the
  section's track.
- `proposed`: a best guess nobody has confirmed (its `note` says what to check).
  Change it to `mapped` to confirm it.
- `skip`: not a study track (17 BeTamuz events, siyumim, guest speakers, mixed
  weekly classes).

The mapping is a file rather than a model because it changes only when the
channel gets a new playlist, it is reviewed like code, and the channel sync and
the tests need it without a database. `place_video(video_id, playlist_ids,
mapping)` sorts one video: one mapped track is `sorted`; failing that, one
proposed track is `proposed`; two tracks are a `conflict`; a playlist missing
from the file makes it `unmapped`; only skipped playlists make it `skipped`.
A mapped playlist outranks proposed and skipped ones, so a class also put in
an event playlist still lands in its track. On the channel's 2,092 videos in
playlists (December 2026), 1,686 sort into a track, 71 are proposed, 335 are in
skipped playlists only, and none conflict.

`manage.py sort_videos --playlist-videos FILE` runs it over a listing of the
playlists' videos (`yt-dlp --flat-playlist -j <playlist address>` lines, which
carry `playlist_id`, or `PLAYLIST VIDEO` pairs) and prints counts by outcome and
track, and the playlists missing from the file; `--channel-videos FILE` (as for
`inventory_media`) adds the videos in no playlist, `--check-library` says
whether each track's group and book exist, and `--format csv` lists every video.
It writes nothing. The channel sync uses the same functions to place a new
upload; matching the video to a perek inside its track is a separate step.

## Known limitations

- After a recording is uploaded, the admin's transcoding step (Elastic
  Transcoder) does not work. The admin now saves the upload anyway and shows a
  warning instead of a 500.
- Parasha Plus and Talmud masechet pages have no previous/next links.
- A Parasha Plus class is named by its parasha as Parasha Study names it (a
  track's own unit title can hold a class's topic); a class on a unit Parasha Study
  does not have (a festival) is named by its own title, without "Parashat". Classes
  with no recording, or whose file is missing from the CDN, are still listed.
- Teacher cards and pages show empty short-bio and "Sefarim taught" sections.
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
tssite.progress                            what a signed-in learner has done: UnitCompletion, LearningDay, RecordingPosition
tssite.schedules                           Schedule, SchedulePause, holiday skip days
tssite.catalog                             what the pages ask: books, perakim, recordings, teachers (as Lesson objects)
tssite.media                               Recording, TeamimReading, the transcoder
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
