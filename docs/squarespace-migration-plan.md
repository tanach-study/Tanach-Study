# Plan: move the Squarespace site into Django

> **Historical (December 2026).** The migration is done: `www.` serves this
> application, and the `app.`, `lachish.` and `sorek.` hostnames mentioned below
> have been retired. `www.tanachstudy.com` is the only hostname the application
> serves (see [../infra/README.md](../infra/README.md#the-server)).

Status: **built and deployed** (to `app.` and the test hosts); `www.` still serves
Squarespace. Left to do: the DNS change that moves `www` here
([infra/README.md](../infra/README.md)) and the Map page (the `hatanakh.com` frame
refuses to be embedded, so it shows nothing). The home page's logo is the
brand's primary logo (see "The brand" in [architecture.md](architecture.md)); the
Squarespace wordmark it replaced is retired.

## Goal

Serve the marketing site and the study site from the one Django application on
`www.tanachstudy.com`, with the marketing pages looking like the ones
Squarespace serves today.

## Decisions

| Question | Decision |
|---|---|
| Marketing content | Plain Django HTML templates plus JSON data files in `web/data/`, the same mechanism the Mishna and Talmud parts pages use (`static_page(...)` views that call `load_data` and render a template). Everything is checked into the repo. Not loaded from the database, no models, nothing editable in the admin. Changes go through PRs. |
| Donate | Keep the Donorbox embed. |
| Sign Up | A dead form for now (no action). The owner integrates Constant Contact later. |
| Contact | A `mailto:` link, no form handling, no SES. |
| DNS | **Stays at Squarespace.** Only the `www` record changes. |
| Hostname | `www.tanachstudy.com` is canonical. The bare domain `tanachstudy.com` is out of scope. |
| Header and footer | Marketing pages use the Squarespace header and footer. |
| Study pages | Keep their existing Django styling. Changing their UI is out of scope. The only change is relative nav and footer links. |
| Fonts | Google Fonts, linked and not self-hosted: Poppins and Inter Tight (exact), and **Jost** for the Adobe font `futura-pt` used in headings (decided; see Fonts). |
| Images | Hosted on our CDN (`cdn.tanachstudy.com/assets/marketing/`), **not in the repo or the Docker image**. Claude prepares a ZIP of the images; the owner uploads it. |
| URL collisions | Where a Squarespace page and a Django page want the same URL, **the Squarespace page keeps the URL and the Django page moves.** Where there is no collision, the Squarespace page is used as is. |
| Which URLs to keep | **All 77.** The events, Emunah Study, legacy "Sefer Study" and draft pages all stay at their current URLs. The legacy sefer pages are not merged into the `/tanach-study/` pages, and the draft pages are not added to the navigation. |
| `robots.txt` | Keep Squarespace's rules, including the AI-crawler blocks. |

## What the crawl found

`www.tanachstudy.com` is a Squarespace 7.1 (Fluid Engine) site. The sitemap
lists **77 URLs**; all return 200.

### Fonts

Computed styles on the live pages show three families:

| Used for | Font | Source |
|---|---|---|
| Body text, nav, buttons, labels | Poppins | Google Fonts (identical) |
| Some UI text | Inter Tight | Google Fonts (identical) |
| Headings (h1) | `futura-pt` (500, 700) | **Adobe Fonts (Typekit), licensed.** Not on Google Fonts |

Plan: link Poppins from Google Fonts, and use **Jost**, a Futura-inspired family
and the closest free match, for `futura-pt`. It is not glyph-identical, so
headings differ slightly from Squarespace; the owner accepted that. Font Awesome 5
(already on the CDN) supplies the icons.

### Third-party pieces

| Page | Dependency |
|---|---|
| `/donate` | Donorbox iframe (`donorbox.org/embed/support-tanach-study`) and `donorbox.org/widget.js` |
| `/map` | iframe of `hatanakh.com/en/map` |
| `/about`, `/emunah-study*` | YouTube video embeds |
| `/contact` | Squarespace form block, replaced by a `mailto:` link |
| `/signup` | Squarespace form block, replaced by a dead form (no action) |
| `/emunah-study` | Squarespace form block with First Name, Last Name and Email and a Submit button, between the episode list and a video. Decided: a dead form (no action), like Sign Up. Before cutover, check where Squarespace sends its submissions and export any existing ones |

### Squarespace header vs. the Django nav

Same logo and the same six links (Home, About, Sign Up, Events, Donate,
Contact). Differences seen in the HTML: Squarespace adds Facebook, Instagram and
YouTube icons and a cart icon, uses Poppins / Inter Tight where Django uses Muli
(15px, 80px-tall white bar), and uses relative links where Django uses absolute
`https://tanachstudy.com/...` ones.

The marketing pages get the Squarespace header. The study pages keep the
Django nav. The one change to the study pages is the target of the nav and
footer links: they point at `https://tanachstudy.com/...`, which is the bare
domain (out of scope, and still served by Squarespace), so they become relative
links (`/about/`) to stay on `www.`. That is a link fix, not a UI change.

### URL inventory

Squarespace paths have **no trailing slash**; Django public URLs **do**. Django
already redirects slash-less requests (`APPEND_SLASH`), so slash-less links keep
working.

| Group | Squarespace paths | Count |
|---|---|---|
| Core | `/home`, `/about`, `/events`, `/signup`, `/donate`, `/contact`, `/map` | 7 |
| Program landings | `/tanach-study`, `/parasha-study`, `/mishna-study`, `/parasha-plus-study`, `/tehillim-study`, `/sefer-study` | 6 |
| Events | `/events/3-nights-of-preparation`, `/events/17-tamuz-day-of-learning`, `/events/rosh-hashana` | 3 |
| Emunah Study | `/emunah-study`, `/emunah-study/intro`, `/emunah-study/episode-1` … `13` | 15 |
| Legacy "Sefer Study" | `/sefer-study-torah` (+10), `/sefer-study-navi` (+21), `/sefer-study-ketubim` (+6) | 41 |
| Drafts | `/new-page`, `/mishna-study2`, `/mishna-introductions`, `/emunah-study-landing`, `/parasha-study-new-landing-page`, `/parsha-study-new-landing-page-parshat-bo` | 6 |

All are rebuilt from Squarespace at the same path. The one exception is `/home`:
`/` also needs to render the home page (today `/` redirects away), and `/home`
keeps working. The drafts are served but not linked from the navigation.

Later (issue #537) the Events pages and the six drafts were removed: those
addresses now return 404, with no redirect, and the footer no longer links to
Events. The outside links on the legacy Sefer Study pages were removed too (the
text stays), and the marketing pages link outside the site only to the hosts
listed under "Outside links" in [architecture.md](architecture.md).

### Collisions

Only one Django route collides with a Squarespace page:

| URL | Squarespace page | Django page | Resolution |
|---|---|---|---|
| `/mishna-study/` | Landing: blurb, podcast links, WhatsApp link, "See Archives" button | The Sedarim card grid | Landing keeps `/mishna-study/`. The grid stays at **`/mishna-study/parts/`**, which already serves it; the "See Archives" button points there. |

The other program prefixes do not collide: Django returns 404 at their roots
and only serves pages below them. I checked each landing's links:

- `/tanach-study`: intro, podcast links, a card and blurb per sefer (34), each
  linking to `/tanach-study/sefarim/<slug>`. All slugs, including the irregular
  ones (`hoshea`, `yonah`, `michah`, `sephania`, `hagai`, `zecharia`, `eichah`,
  `nehemya`), resolve in Django.
- `/parasha-study`: intro, podcast links, five sefer cards linking to
  `/parasha-study/sefarim/<sefer>`.
- `/parasha-plus-study`: intro, podcast links, and per-track lists (archaeology,
  analysis, ramban, midrash, haftara, rashi, missvot, harambam) with a link per
  sefer to `/parasha-plus-study/sefarim/<track>/<sefer>`. These match the
  Django route.
- `/talmud-study/`: Squarespace has no landing, so Django's parts page stays.

So each landing is added at its prefix root and the study pages stay below it.

Things that depend on `/mishna-study/` being the Django grid and must change
with it: the smoke test in `.github/workflows/server-image.yml` and the health
check in `infra/files/tanach-deploy.sh` both request `/mishna-study/`. They
should request `/mishna-study/parts/` (or a dedicated health path).

## Approach

The pages are rebuilt on simple structures; none of Squarespace's markup or CSS is
carried over (a first attempt that copied it was 46,000 lines and was dropped).

1. **Content as data.** Each page is an entry in `web/data/marketing/pages.json`: a
   title and a list of content blocks (text, image, video, button, cards, form and
   so on), extracted once from the Squarespace pages. A few pages belong to a
   collection (the Emunah Study episodes, the legacy Sefer Study pages); the
   collection's page lists them and each links to its neighbours.
2. **One template.** `marketing/page.html` draws every block type, inside a base
   template with the header and footer. About 75 lines of our own CSS and 20 of
   JavaScript (the mobile menu and the forms) replace Squarespace's.
3. **Looks like Squarespace, not a copy.** The same fonts (Poppins, Jost for the
   headings), colours, logo, header, footer and content, in a simpler layout: one
   column, no Squarespace grid.
4. **Images on the CDN.** The pages use 262 images (`assets/marketing/` on
   `cdn.tanachstudy.com`, never in the repo or the image), downloaded from
   Squarespace and uploaded by the owner.

## Infrastructure and DNS

All through the Terraform workflow, per `AGENTS.md`. DNS stays at Squarespace,
so there is no Route 53 zone and no nameserver change.

- **Certificate:** the existing `*.tanachstudy.com` wildcard already covers
  `www.tanachstudy.com`. No new certificate is needed.
- **CloudFront:** add `www.tanachstudy.com` to `additional_hostnames` in
  `infra/variables.tf`.
- **DNS at Squarespace:** at cutover, change the `www` record from the
  Squarespace target to a CNAME to the CloudFront distribution
  (`staging_cloudfront_domain`), the way `app`, `lachish` and `sorek` already
  are. Lower its TTL a day before. Change no other record. Rollback is pointing
  `www` back at Squarespace, so keep the Squarespace site live until the switch
  has been verified.
- **Bare domain:** out of scope. `tanachstudy.com` stays an A record at
  Squarespace and is not touched.
- **Django settings:** add `www.tanachstudy.com` to `HOST`; `ROOT_REDIRECT_URL`
  should stop redirecting `/` on `www.` (the home page is served there). `app.`
  and `lachish.` keep their current behavior. `app.` keeps serving too; nothing
  redirects it.
- **Caching:** marketing pages never change between deploys, so wrap them with
  `static_page(...)`. There are no form handlers, so no CSRF and no uncached form
  path are needed. If forms are added later they need a CloudFront behavior with
  caching disabled, since the cache policy forwards no cookies.
- **`robots.txt`:** served from Django, the same on every host: it allows
  crawlers (an empty `Disallow`). There is no sitemap.

## Phases

1. **Decisions and inventory (this document).**
2. **Framework.** The view, template, stylesheet and script; the About page.
3. **Core pages:** home, About, Donate, Map, Events (and its three event pages),
   Sign Up, Contact. Deploy to `sorek.` and review.
4. **Program landings.** Add the landing pages; move the Mishna grid link; fix the
   CI and deploy health checks.
5. **Emunah Study, legacy "Sefer Study" and draft pages.**
6. **Links, SEO and cleanup.** Relative nav and footer links on the study pages;
   `robots.txt`; canonical and Open Graph tags carried over; Search Console
   updated.
7. **Cutover.** Add `www.` to Terraform and `HOST`, apply, deploy, change the
   `www` record at Squarespace, verify, then watch for a week.
8. **Docs.** Update `README.md`, `docs/architecture.md` and `infra/README.md`,
   which describe Squarespace as the marketing site.

Each phase is its own branch and pull request.

## Risks

- **SEO.** Squarespace's sitemap is what Google has indexed; every one of the 77
  URLs must still answer 200 at the same path after cutover. (The new site has no
  sitemap of its own.)
- **Image weight and CDN cost.** 39 MB of images on the CDN; fine, but note the
  originals are large (some are phone photos).
- **Single server.** One t3.micro serves everything; marketing pages are
  cacheable, so the added load should be small.

## Open questions

None at the moment.
