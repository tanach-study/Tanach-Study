# Migration plan: merge the Django repo in, move the UI to Django, retire Gatsby

Status: Phases 0 and 1 are done (see [phase-1-ui-port.md](phase-1-ui-port.md)). Phase 2: `app.tanachstudy.com` and `lachish.tanachstudy.com` are now served by the new Django server (Docker on EC2 behind CloudFront), and the Gatsby code, its leftover `static/` files and the parity tools (`server/tools/parity/`) have been deleted from the repository (the last commit that has them is `23ca4d5`). Still to do: delete the old Gatsby CloudFront distribution and S3 bucket after the rollback window, and retire the old EC2 box.

## Goals

1. Bring `tanach-study/ts-files` (Django) into this repo, with git history preserved.
2. Move the `app.` UI from Gatsby/React to server-rendered Django templates, with the same styling and layout.
3. Delete Gatsby and everything that exists only to build and deploy it.

Everything else is out of scope (see the end of this document).

## Current state

| Host | What it is | Where it lives |
| --- | --- | --- |
| `www.tanachstudy.com` | Squarespace marketing site | Squarespace (unchanged) |
| `app.tanachstudy.com` | Gatsby 5 static site on S3 + CloudFront | this repo |
| `lachish.tanachstudy.com` | Django admin, `/all` JSON, RSS/Atom/podcast feeds | `tanach-study/ts-files`; runs on a single EC2 instance behind gunicorn |
| `cdn.tanachstudy.com` | S3-backed audio, images, static text | S3 bucket, kept long term (unchanged) |

Today `gatsby-node.js` downloads `lachish.../all` at build time and generates about 1,500 pages. The pages use Materialize CSS, CSS modules and a few React components: the part tabs, the Hebrew/English language selector, and the audio/video player. After the migration, Django queries the database itself and renders the same pages.

## Decisions

- **Django stays at `lachish.tanachstudy.com`.** The new UI is served from the same host, under the same paths the Gatsby site uses today (for example `lachish.tanachstudy.com/tanach-study/sefarim/yehoshua`). `app.` keeps serving Gatsby, untouched, until cutover. No new hostname is introduced.
- **`noindex` on `lachish.`** Django sends `X-Robots-Tag: noindex` on every response for the `lachish.` host, so the admin, the feeds and the new UI copy are not listed by search engines. The header is applied by hostname, not globally: after cutover `app.` is served by the same Django and must stay indexable. No other access gating.
- **Same styling and layout.** Keep Materialize and the existing CSS. The CSS modules become ordinary stylesheets with the class names unchanged. The icon font, Google Fonts and logos stay as they are. The five program color themes (Tanach, Mishna, Parasha, Parasha Plus, Talmud) become CSS variables set per page.
- **Same URLs.** Every `/tanach-study/...`, `/mishna-study/...`, `/talmud-study/...`, `/parasha-study/...`, `/parasha-plus-study/...` and `/teachers/...` path stays the same, because the feeds and podcast clients depend on them. None of them collide with Django's existing routes (`/admin`, `/all`, `/feeds/...`, `/schedule...`).
- **No frontend build.** Templates plus a small amount of plain JavaScript for the tabs, language selector, player and mobile nav. No React, Node or bundler.
- **Sefaria credit** stays in the footer.
- **Django was developed in a subdirectory (`server/`)** because Gatsby occupied the repo root. After Gatsby was deleted it was moved to the repo root (older docs and commits still refer to `server/`).

## Phase 0: import Django

- Make a throwaway full clone of `ts-files` and scan its history for committed secrets before importing it.
- Run `git filter-repo --to-subdirectory-filter server` on that clone, then merge it into this repo with `--allow-unrelated-histories`. Only `main` is imported. Merge the PR with a merge commit, not squash or rebase, or the history is flattened.
- Rewrite `#N` references in the imported commit messages to `tanach-study/ts-files#N`.
- Move the `ts-files` CI workflow into this repo's root `.github/workflows/` with a path filter (done; `deploy/sync.sh` has since been removed in favour of the Docker deploy).
- Archive `ts-files` with a README pointing here. Its open Dependabot PRs and the `temp-hacks` and `restructure` branches stay behind.
- Nothing about the running Django changes in this phase.

## Phase 1: serve the UI from Django, on `lachish.`

- **Views and templates.** Replace each Gatsby template with a Django view plus a template, mirroring the existing grouping and ordering logic from `gatsby-node.js` (sorted by division, section, unit and part sequence). Pages to port:
  - home, sefarim, perakim, masechtot, dapim, teachers, teacher detail, 404
  - the Mishna and Talmud parts pages and the Yerushalmi page
  - the nav and footer
- **Data.** Views query the ORM directly. The `/all` endpoint stays untouched, because other consumers may use it.
- **Static assets.** Move `src/layouts/*.css`, the module CSS and the static fonts and images into Django static files. Materialize is loaded as it is today.
- **Static text.** The Tanach and Mishna JSON files are served as they are now, so the text-rendering code moves into the templates or a small script.
- **noindex.** Add the hostname-conditional `X-Robots-Tag: noindex` header (middleware) for `lachish.`.
- No hostname or `ALLOWED_HOSTS` change is needed in this phase, since the UI is served from the existing host.

**Parity check.** Generate the full list of URLs the Gatsby build emits and confirm that `lachish.` responds 200 for every one. For the key page types of each program, take screenshots of `app.` and `lachish.` side by side and fix visual differences.

## Phase 2: cutover and removal

- Serve the same Django deployment on `app.` as an additional hostname (add it to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`, repoint `app.`), and keep the old S3 bucket for a rollback window. On the `app.` host, `/` redirects to `https://tanachstudy.com`, matching today's behavior, and the `noindex` header is not sent.
- Delete the Gatsby code and tooling:
  - `gatsby-*.js`, `src/`, `lib/`, `package.json`, `yarn.lock`, `.pnp.*`, `.eslintrc.json`
  - `.github/workflows/build-upload.yml`
- After the rollback window, retire the Gatsby site bucket (`app.tanachstudy.com`, and `beta.tanachstudy.com` if it still exists) and the Gatsby deploy secrets. The `cdn.tanachstudy.com` bucket is a separate bucket and is **not** touched: it stays long term, and Django keeps using it for audio and images.

*To be fleshed out later: the detailed cutover procedure, including how to compare the old and new sites beyond the parity check above.*

## Out of scope

Everything else is deferred, including:
- Bumping Django or any other dependency
- Dev containers, new test infrastructure, CI beyond moving the existing workflow
- Model or data-model changes
- The known problems found during exploration (Elastic Transcoder, prev/next bugs, the incomplete Talmud choices, and so on)
- New features (accounts, history, playlists, sync, a mobile API)
- A redesign
- Changes to hosting. Django stays on the single EC2 instance with gunicorn; improving that is deferred. Note that at cutover, public `app.` traffic moves from S3/CloudFront to that one instance.
- Changes to `www.` or Squarespace
