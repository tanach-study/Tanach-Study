# Migration plan: Gatsby + Django → single repo, Next.js frontend

Status: **draft for review**. Nothing in this document has been implemented.

## Goals

- Retire Gatsby (deprecated) in favour of Next.js.
- Consolidate `tanach-study` (frontend) and `ts-files` (Django admin) into one repo.
- Stay on AWS and keep the number of moving parts low.
- Port first, redesign second.
- Keep every existing public URL working (podcast feeds and subscribers depend on them).

Non-goals (for now): replacing Django, moving `www.` off Squarespace, changing the data model.

## Current state

| Host | What it is | Where it lives |
| --- | --- | --- |
| `www.tanachstudy.com` | Squarespace: marketing, events, per-sefer landing pages | Squarespace |
| `app.tanachstudy.com` | Gatsby 5 static site → S3 + CloudFront | this repo |
| `lachish.tanachstudy.com` | Django 5.1 + Postgres: admin, `/all` JSON, RSS/Atom/podcast feeds, schedules | `tanach-study/ts-files` |
| `cdn.tanachstudy.com` | S3-backed audio, images, and static text assets | S3 |

How the frontend works today:

- `gatsby-node.js` downloads `lachish.../all` at build time (about 6,200 classes, 7.8 MB of JSON), groups it by hand, and calls `createPage` for about 1,500 pages. Each page receives its slice of data as page context.
- GitHub Actions builds and syncs to S3 on push to `master` and on a cron (02:10 and 14:10 UTC), so a new class can take up to 12 hours to appear. The build job has a 3-minute timeout.
- Tanach and Mishna text is static JSON (`static/tanach`, `static/mishna`), sourced from Sefaria.
- Five programs (Tanach, Mishna, Parasha, Parasha Plus, Talmud) are themed via `src/app-context.js`.

How the backend works today:

- `Class` is one wide table with five hierarchy levels (division, segment, section, unit, part, plus series), each with `_name`, `_title`, `_sponsor`, `_sequence` columns.
- `TalmudStudy`, `Teacher`, `Teamim`, `Schedule`, `SchedulePause`, `TalmudSponsor` complete the model.
- Audio uploads in the admin trigger AWS Elastic Transcoder jobs.
- Public feeds embed app URLs via `Class.get_location()`.

## Known problems to fix along the way

1. **Elastic Transcoder is likely shut down.** AWS announced end-of-life for November 2025 (verify). If so, `create_transcoder_job` in `tssite/models.py` is failing or silently skipped. Replace with MediaConvert, or drop transcoding if it only normalizes MP3s.
2. **Broken prev/next navigation** for Parasha Plus and Talmud in `gatsby-node.js` (indexes objects as arrays, builds wrong URLs).
3. **Incomplete Talmud admin choices**: `masechetot_by_seder` in `models.py` lists only Berachot and Shabbat.
4. **Dead constraint**: `TalmudStudy`'s `UniqueConstraint` is never added to `Meta.constraints` and references a nonexistent `amud` field.
5. **`/all` is unauthenticated and uncached**, and shares an origin with the admin.
6. **Everything on `Class` is free-text**, with no enforced hierarchy.

## Decisions

- **Hosting: stay on AWS.** Details under Phase 1. Infrastructure is set up by hand (click-ops) for now.
- **Rebuild cadence:** scheduled rebuilds plus a manual trigger; no instant-publish hook.
- **Interim host: `new.tanachstudy.com`.** The port is deployed there until it reaches parity. `app.` keeps serving Gatsby untouched, so there is no routing between the two. Cutover is a single CloudFront alias / DNS change. `new.` serves `X-Robots-Tag: noindex` until cutover, so it does not compete with `app.` in search.
- **Repo layout: convert this repo into the monorepo** rather than creating a new one. `ts-files` is imported with `git subtree` or `git filter-repo` so its history is preserved. This repo's history and PR trail stay intact.
- **Port first, redesign second.** The redesign is built on the Next.js component layer once parity ships.
- **Sefaria attribution.** Confirmed with Sefaria: the only requirement is a credit in the footer. The new footer keeps it.

Target layout:

```
apps/web/        Next.js (TypeScript)
apps/admin/      Django (from ts-files, history preserved)
packages/        shared types / fixtures (as needed)
docs/            this plan, runbooks
.github/         CI for both apps
```

## Phase 0: safety net (about 1 week)

- Convert the repo layout (above) without changing behaviour. Gatsby stays working at the top level until Phase 2.
- Snapshot `/all` as a fixture, and record every URL the Gatsby build generates (a script that walks `gatsby-node.js` logic or crawls `app.`). This list is the parity contract.
- Record every URL the feeds emit (`get_location()` and the feed links).
- Create `new.tanachstudy.com` DNS + ACM certificate + S3 bucket + CloudFront distribution by hand in the AWS console (click-ops). Record each step and setting in `docs/runbook-new-site.md` so it can be reproduced or codified later.

## Phase 1: Next.js parity (2–3 weeks)

- Next.js App Router + TypeScript in `apps/web`. Tailwind replaces Materialize.
- A typed data layer (`lib/catalog.ts`): fetch `/all` once at build, validate with a schema, expose `getSefer()`, `getPerek()` etc., and compute prev/next in one place (fixing problem 2).
- Pages via `generateStaticParams`, with `output: 'export'`. Same URL structure as today.
- Port the five program themes to CSS variables, and port the media player, teamim card, and language toggle.
- Keep the Sefaria credit in the footer.

**Hosting on AWS: static export to S3 + CloudFront, as today.** This is the fewest new moving parts: it is the same hosting model as the current site, with no Lambda or server to operate. Content updates keep the current model: a scheduled GitHub Actions rebuild (the existing twice-daily cron) plus a manual `workflow_dispatch` trigger for when something needs to go out sooner. Instant rebuilds are not a requirement, so there is no Django-to-GitHub hook.

Trade-off, stated plainly: the site has no server-side runtime (no on-demand revalidation, no API routes). If the redesign later needs those (search, personalization, progress tracking), the upgrade path is OpenNext/SST (Lambda + CloudFront + S3) or Amplify Hosting, and the app code carries over largely unchanged.

Parity check: diff the URL list from Phase 0 against the Next build output (must be identical, or each difference has a 301), and spot-check page content for each program.

## Phase 2: cutover and backend cleanup (about 1 week, then ongoing)

- Point `app.` at the new CloudFront distribution (or add it as an alias). Keep the old bucket for a rollback window, then retire it and the Gatsby workflow.
- Lock `lachish.` down: the admin behind auth, and `/all` served from a cached, authenticated or build-only path rather than open and uncached.
- Replace Elastic Transcoder (problem 1).
- Fix model issues 3 and 4. Add TextChoices and constraints.
- Optional: normalize `Class` into `Program → Division → Segment → Section → Unit → Part` (problem 6). Do this only after cutover, behind a compatibility view so the feeds and frontend don't change.

## Phase 3: redesign and new features (open-ended)

- Redesign on the Next.js component layer (Claude Design output can slot in as typed, themeable components).
- Candidates the architecture makes cheap: search across classes and teachers, a persistent audio player, listening progress, personalized schedules, proper Hebrew/English with RTL.
- Fold the Squarespace content (sefer landing pages, events) into the app once the design is settled. Leave `www.` alone until then.
- Only consider replacing Django (e.g. Payload CMS or Drizzle on the existing Postgres) if the admin becomes a bottleneck. Feeds, schedules, and the `hdate` logic would all need porting.

## Rough effort

Phases 0–2 are about 5–6 weeks of part-time work. Most of it is the Next port. The risk is concentrated in URL parity and feed stability rather than in the UI.

## Open questions

1. Should `new.` be gated (basic auth / IP allowlist) in addition to `noindex`? `noindex` only asks search engines not to list the site; it does not stop anyone who has the URL.
