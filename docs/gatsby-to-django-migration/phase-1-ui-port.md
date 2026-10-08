# Phase 1: port the Gatsby UI to Django templates

Status: **approved plan, implementation in progress.** This is the detailed plan for Phase 1 of the [overview](overview.md): serve the `app.` UI from Django, on `lachish.`, with the same styling, layout and URLs as the Gatsby site. Cutover (Phase 2) is not part of this document.

## Findings that shaped the plan

- **The live `app.` site is stale.** The `Build & Upload Gatsby` workflow has the state `disabled_inactivity` (last updated 2024-02-01); GitHub disables scheduled workflows after 60 days without repo activity. `app.` is therefore an early-2024 build, and classes added since then do not appear on it. The cutover will show about 20 months of new content at once.
- **The live site is still a valid reference for layout.** The Gatsby code has not changed since then, so `app.` shows what the markup and styling should look like. For data, the reference is the current Gatsby code run against today's `/all`.
- **Audio URLs differ from the 2024 build.** Today's `/all` returns audio as relative paths (`/archives/...`), while the live pages use absolute `https://cdn.tanachstudy.com/archives/...` URLs. The templates build audio URLs as the CDN base plus the stored path.
- **Likely cause, noted but out of scope:** Django 5.1 removed the `DEFAULT_FILE_STORAGE` setting, and `tsAdmin/settings.py` still uses it. On Django 5.1.7 the default storage is therefore `FileSystemStorage` (verified), which explains the relative paths. It also means files uploaded through the admin since that upgrade are probably written to the server's disk rather than to S3.
- **Page inventory** (replaying `gatsby-node.js` against today's data):

  | Section | Pages |
  | --- | --- |
  | Tanach Study | 34 sefer, 749 perek |
  | Parasha Study | 5 sefer, 54 parasha |
  | Mishna Study | 32 masechet, 232 perek, plus 2 parts-list pages |
  | Parasha Plus | 41 sefer/track pages (9 tracks) |
  | Talmud Study | 2 masechet, 195 daf, plus 2 parts-list pages |
  | Teachers | 54 teacher pages, 1 list page |
  | Other | Yerushalmi, 404 |

  Total: about 1,400 dynamic pages. URLs end in a trailing slash on `app.`, and slash-less URLs redirect to them; Django's `APPEND_SLASH` does the same.

## Decisions

- **Text is rendered on the server.** The Tanach and Mishna JSON files are read by Django and rendered into the page; there is no client-side fetch and no spinner. The JSON files move into `server/web/data/` (a `git mv`, so history follows), because Gatsby's `static/` directory is deleted at the end of the migration. One division file is loaded at a time and cached.
- **Faithful port.** Behavior is ported as-is, including quirks and broken links (listed below). A cleanup pass comes after Phase 1.
- **No page titles yet.** The old pages have none; adding them is deferred to keep the diff small.
- **One teacher-slug function.** The current code builds teacher URLs two different ways, so some links 404. The port uses a single function everywhere.
- **Static file serving is left as it is.** Optimizing how static files are served is a later task.
- **No changes to existing server code.** Views read the ORM directly. `/all` and the feeds are untouched.

## Architecture

- **New Django app `server/web/`**: views, templates, static files, template filters (gematriya, teacher slug, CDN URL) and the data layer. It is mounted in `tsAdmin/urls.py` without changing any existing route.
- **Data layer `web/catalog.py`.** Views query only the rows each page needs (`select_related('teacher')`, prefetched teamim). The ordering rules reproduce `gatsby-node.js`: records sorted by division, section, unit and part sequence; integer-like unit keys ascending numerically, as JavaScript object keys behave; neighbours for prev/next computed exactly where Gatsby computed them.
- **Templates.** A `base.html` (head, nav, footer) plus partials for the shared pieces. The markup keeps the original Materialize classes so the styling matches by construction.
- **Program themes.** The `programs` table in `app-context.js` becomes a Python dict, and each view picks its program explicitly (Talmud, Teachers and Yerushalmi use the default Tanach theme, as they do today).
- **Static assets.** Materialize 1.0.0 CSS is vendored as a file. The CSS modules are merged into one `site.css` with the same class names, scoped where they could collide with Materialize. The Google Fonts link and the icomoon CSS are unchanged.
- **JavaScript.** One plain `site.js`, no build step. All variants of a selection (parts, languages, audio/video) are pre-rendered into the HTML and toggled with `hidden`, so there are no round trips and the content is in the first response.
- **`noindex`.** Middleware sends `X-Robots-Tag: noindex` for the hosts listed in the `NOINDEX_HOSTS` setting (default `lachish.tanachstudy.com`). It is by hostname so that `app.` stays indexable after cutover.

## PR sequence

Each PR is a draft, stacked on the previous one, and is reviewed and deployed to `lachish.` in order.

1. **Foundation.** The `web` app, base template, nav and footer, 404, vendored CSS and fonts, the program themes, the mobile-nav JS, the `noindex` middleware, and `sync.sh` updated to include `web/`. The pages that need no database ship with it: `/mishna-study/`, `/mishna-study/parts/`, `/talmud-study/`, `/talmud-study/parts/`, `/yerushalmi/`.
2. **Parity tooling.** `server/tools/parity/`: a loader that fills a local database from `/all`, a script that lists the pages Gatsby generates (the real `gatsby-node.js` with a stubbed `createPage`), and crawl, compare and screenshot scripts. It has its own requirements and does not touch the app's dependencies.
3. **Catalog layer and Tanach Study.** Sefarim, perakim, teacher block, audio player, teamim card, part tabs and the text viewer. This builds most of the shared partials.
4. **Parasha Study.** The parts list, the player, and the part-range text filter.
5. **Mishna Study.** Masechet and perek pages, the combo audio/video player, the mishnayot list and the text.
6. **Parasha Plus and Talmud Study.**
7. **Teachers** (list and detail pages).
8. **Parity pass.** Run the full comparison, fix the differences, and add the favicons and web manifest.

## Verifying parity

- **Page inventory.** Run the real `gatsby-node.js` under Node with a stubbed `createPage`; this lists exactly the pages Gatsby would generate, including prev/next. Check that Django returns 200 for every one.
- **Reference build.** The live `app.` is stale, so the data reference is the current Gatsby code run against today's `/all`.
- **Data and visual checks.** Compare extracted facts per page (links, audio sources, teacher names, sponsors), then compare rendered text and screenshots with a headless browser at desktop and mobile widths, against a local Django loaded from `/all`.

## Quirks of the Gatsby site that the port preserves

- Parasha Plus and Talmud masechet pages never show prev/next links.
- On `/teachers/`, each teacher card renders an empty short-bio line.
- Teacher pages always show an empty "Sefarim that X taught" section.
- `?part=` is ignored on Tanach pages.
- On Parasha Study, the "Entire Parasha" text tab renders nothing.
- On Parasha Study, a part whose text starts mid-chapter is shown from verse 1 of that chapter (the start verse is ignored).
- The Talmud masechet "previous" link is built with a wrong prefix, but only for a seder with two or more masechtot, which the current data does not have.

## Out of scope

Cutover and hosting; models and data; dependency or Django upgrades; page titles; the fixes for the quirks above; the storage-setting issue noted under Findings; new features; the redesign.
