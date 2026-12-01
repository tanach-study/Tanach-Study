# Data model, typing and module boundaries

Status: **in progress** (PR 1 typing and PR 2 boundaries are written; PRs 3 to 5 follow). This is the long-lived spec for the clean-up described in
the five pull requests at the end. It is written so a person or an agent can pick
up one PR without reading the conversation that produced it. When a PR changes
what is described here, change this file in the same PR.

## Goals

1. Replace the denormalized `Class` model with a model each feature can build on.
2. Strong typing everywhere: `mypy --strict` with `django-stubs`, `Any` banned.
3. Lint rules that enforce both, in CI.
4. Clear interfaces between modules, so others can collaborate on the app in
   parallel without stepping on each other.

Out of scope for now: a mobile app and an API layer, background jobs and
notifications, per-pasuk text in the database, storing progress for anonymous
visitors (never: it is hard to protect from abuse). Those are designed below
only so today's choices leave room for them.

## What exists today (measured on a production dump, 30 Nov 2026)

| Table | Rows | Notes |
|---|---|---|
| `Class` | 5,863 | one row = one recording of one passage, with its whole ancestry copied in |
| `Teamim` | 803 | a reader's cantillation recording for a `Class` |
| `TalmudStudy` | 364 | a second, separate model for the Talmud, 195 distinct dapim |
| `Teacher` | 72 | |
| `Schedule`, `SchedulePause` | 1, 7 | |

`Class` carries six levels (`division`, `segment`, `section`, `unit`, `part`,
`series`), each with `_name`, `_title`, `_sponsor`, `_sequence`. The same
columns mean different things per division:

| Division | segment | section | unit | part | rows |
|---|---|---|---|---|---|
| `torah` (Parasha Study) | none | sefer | parasha | part (a chapter:verse range) | 314 |
| `neviim_rishonim`, `neviim_aharonim`, `tere_assar`, `ketuvim` | none | sefer | perek | `a`/`b` or none | 777 |
| `mishna` | seder | masechet | perek | mishna number | 4,265 |
| `parasha` (Parasha Plus) | track (midrash, rashi...) | sefer | parasha | none; `series` first/second | 507 |

Facts that shape the design:

- The ancestry is **almost** consistent: of about 13,600 distinct nodes, 13
  have attributes that disagree between rows (see [Data to fix](#data-to-fix-before-the-backfill)).
  So it normalizes cleanly.
- Every `Class` row is unique on its full key: no passage has two recordings
  yet, but `TalmudStudy` already does (several teachers per daf).
- 2,458 rows have no audio (2,302 mishna, 156 parasha plus): placeholders for
  classes not recorded yet, still shown in lists and counted by schedules.
- `audio` (a stored path) and `audio_url` (an absolute URL) say the same thing in
  1,849 of 1,853 rows where both are set; 4 differ.
- Sponsors are free text repeated on every row (104 sections, 828 segment rows...).
  The Talmud has a separate `TalmudSponsor` table instead.
- The Hebrew and English text is JSON in `web/data/` (identical to the CDN copy).
  The database holds no text.
- Business rules hide in the `Class` columns: a schedule walks
  `division_sequence` 2 to 5; ordering is `division, section, unit, part, series,
  segment` sequence; "introduction" is unit `"0"`.

## Target model

One Django app (`tssite`, a single migration history, as decided) split into
Python packages by domain. Models can be shared; the packages are the isolation.

### Built now (PR 3 to 5)

```
people.Teacher                       (existing, unchanged)

library.Corpus      key PK ('torah', 'neviim_rishonim', ..., 'mishna', 'talmud', 'parasha')
                    name, title, sequence, sponsor -> Sponsor?
library.BookGroup   corpus, slug, name ('Seder'), title, sequence, sponsor?     seder | track
library.Book        group, slug, name ('Sefer'/'Masechet'), title, sequence, sponsor?
library.Unit        book, slug, name ('Perek'/'Parasha'/'Daf'), title, sequence, sponsor?
library.Part        unit, slug ('' = the whole unit), name, title, sequence, sponsor?,
                    start_chapter, start_verse, end_chapter, end_verse
library.Series      corpus, slug ('first', 'second'; '' = none), name, title, sequence
library.Sponsor     text (unique)  -- one row per distinct dedication; Talmud's three lines joined

media.Recording     part, series, teacher?, audio (file, nullable), audio_url, video_url, date?,
                    legacy_key (until PR 5)
media.TeamimReading recording, reader (Teacher), audio, legacy_key (until PR 5)

schedules.Schedule, schedules.SchedulePause   (existing, moved)
```

Rules the schema enforces:

- `UNIQUE (corpus, slug)` on `BookGroup` and `Series`, `(group, slug)` on `Book`, `(book, slug)` on `Unit`,
  `(unit, slug)` on `Part`: the keys that URLs are built from.
- Every book has a group and every recording a series, however empty: slug `""`
  means "none" (no seder, no series), which keeps every unique key a plain column.
- A `Recording` points at the finest node, a `Part`. A whole-unit recording points
  at the unit's `Part` with slug `''`, so there is exactly one way to address a
  recording (today's `part_sequence = 1` for such rows keeps its meaning).
- The talmud's `TalmudStudy` becomes a `Corpus('talmud')` with `Group` = seder,
  `Book` = masechet, `Unit` = daf, one `Part` per daf, and a `Recording` per row.
- `Series` is a table because `first` / `second` carry a title and a sequence.
- Sponsor text is stored once. A node's sponsor is optional.

Why one `Part` per recording target rather than a `Recording.unit` plus an
optional `Recording.part`: one foreign key, no case where the two disagree, and
progress, notes, and transcripts later point at a `Part` or a `Recording`.

### Designed, not built (leave room, write no code)

| Domain | Models | Hangs off |
|---|---|---|
| `learning` | `Progress(user, part, learned_at, count)`, `ListenPosition(user, recording, seconds)`, `Note(user, passage, body)`, `Playlist`, `Siyum` | `Part`, `Recording`, `Passage` |
| `library` | `Passage(book, start_chapter, start_verse, end_chapter, end_verse)`: a reference range. Parts, parashot and haftarot become ranges over it | `Book` |
| `media` | `Transcript(recording)` + `TranscriptSegment(start_ms, text)`, `Image(passage, license, credit, review_status)`, `Video(passage)` | `Recording`, `Passage` |
| `resources` | `ExternalLink(passage, site, url, synopsis)` (Sefaria, hatanach.com, Har Etzion) | `Passage` |
| `programs` | `Track` (daily Tanach, parasha, mishna, daf yomi), `UserSchedule(user, track, pace, start_date)` generated from a template | `Unit`, `Part` |
| `notifications` | `Subscription(user, channel, time, timezone)`, `SendLog` | `UserSchedule` |
| `editorial` | a shared `ReviewState` (`suggested`, `confirmed`, `rejected`) used by images, transcripts, links | everything user-visible |
| `community` | `Group`, `Dedication` (a sponsor attached to a day) | `Sponsor`, `Part` |

Anonymous visitors have no stored progress, ever.

### Text: structure in the database, text on the CDN

The database holds **structure only**: books, units, parts, verse counts. A verse
is addressed by `(book, chapter, verse)` integers, never by a row. The text
stays static JSON, one file per perek at an immutable, versioned CDN path
(`/text/v1/<corpus>/<book>/<chapter>.json`), cached for a year. Per-pasuk text
then changes files and a typed loader, not models. Notes, highlights and
progress reference `(book, chapter, verse)`, so they do not depend on how the text is stored.
Until the text is moved, `web/data/` stays as it is.

## Typing

- `mypy --strict` with `django-stubs` (plugin) in CI, plus `disallow_any_explicit`,
  `disallow_any_generics`, `warn_return_any`.
- Ruff adds `ANN` (including `ANN401`, which bans `Any`), `TC`, `PYI`, `PL`
  (selected), `SLF001`, `TID`, `ARG`, `RET`, `SIM`, `PT`.
- **pydantic** parses every file we read (`web/data/*.json`, the skip-days file)
  into typed models at the boundary; frozen pydantic models are also the read-side
  objects the views and feeds consume (`library` returns them, not ORM rows).
  `TypedDict` is used only where a plain dict must cross a framework API.
- A short, commented allowlist of `# type: ignore[code]` is allowed at true
  framework boundaries (Django internals); `# type: ignore` without a code and
  `Any` are not.

## Boundaries

`tssite` and `web` stay. Packages inside them are the modules (as built in PR 2):

```
tssite/core        shared helpers: CDN urls (files.py), page paths (paths.py), upload paths (audio_paths.py)
tssite/validators  upload validation (kept at its old path: migrations name it)
tssite/people      Teacher, name formatting
tssite/library     the structure: Corpus, BookGroup, Book, Unit, Part, Series, Sponsor; text loading, gematriya; data/ (Tanach, Mishna text)
tssite/media       Recording, TeamimReading, the Elastic Transcoder client
tssite/catalog     what the pages ask: books, perakim and their recordings, teachers lists (reads `legacy` until PR 4)
tssite/schedules   Schedule, SchedulePause, holidays (+ skip_days.json)
tssite/legacy      Class, Teamim, TalmudStudy, TalmudSponsor and the backfill, until PR 5 deletes it
tssite/feeds, tssite/views, tssite/urls    RSS / Atom / podcast / schedule feeds, /all
tssite/models      the one place Django imports models from; re-exports the above
web/               views, templates, marketing, accounts
```

Layers, enforced by **import-linter** (a failing contract fails CI; run `uv run lint-imports`):

```
tssite.urls
web | tssite.views | tssite.feeds
tssite.schedules
tssite.catalog
tssite.media
tssite.library | tssite.legacy
tssite.people
tssite.core | tssite.validators
```

- A package exposes its public surface in `api.py` (`people`, `library`, `media`,
  `catalog`, `schedules`); everything else in the package is private. `legacy` has
  no `api`: only the catalog reads it. `tssite.models` is imported only by Django
  and the migrations.
- `catalog.api` exposes its submodules as namespaces for now. PR 4 narrows them to
  functions that return plain typed objects, once the recordings are normalized.
- Models are shared across packages (one app, one migration history); a
  cross-package foreign key or query goes through the owning package's `api`.

Go's packages are the model: the exported surface is `api.py`; the compiler's
role is played by import-linter.

## Migration plan (expand, then contract)

AGENTS.md: deploy applies migrations while the old container still serves, so
each step works with the previous code too.

1. **PR 3, expand.** New tables are added; a data migration copies `Class`,
   `Teamim` and `TalmudStudy` into them, idempotently (upsert by natural key).
   The running code still reads `Class`. Reversible (the new tables are dropped).
2. **PR 4, cut over.** A second run of the same idempotent backfill at the
   start of the deploy captures rows edited in the old admin since PR 3. Views,
   feeds, schedules and the admin read and write the new models. `Class` is
   no longer written.
3. **PR 5, contract.** After PR 4 has been deployed and checked, drop the old
   tables and `tssite/legacy`.

Verification, not trust: a **golden crawl** loads the production dump into
SQLite and fetches every public URL, every feed and `/all`, storing a hash per
response. It runs before and after each PR; the differences must be empty or an
explicit, approved list. The 1,757 URLs derived from the 30 Nov dump are the baseline
(345 answer 404 today, e.g. masechtot without text; that stays).

A rollback after PR 3 or PR 4 is safe: the old table is untouched until PR 5.

### Data to fix before the backfill

A normalized model has one value per node, so rows that disagree about a node
need a decision. `manage.py backfill_library --report` lists them; these are all
of them in the 30 Nov dump (everything else, about 13,600 nodes, normalizes
exactly). They look like typos and half-finished edits:

| Node | Values |
|---|---|
| mishna corpus sponsor | `... A"H` (4,263 rows), `... A\"H` (2) |
| mishna / introduction group sponsor | Stephanie Sultan (39), Leon & Dorothy Segal (1) |
| mishna / nezikin / bava-kamma book sponsor | Joe Zalta family (62), none (26) |
| mishna / introduction / perek-helek book sponsor | Stephanie Sultan (14), none (1) |
| torah / bereshit book sponsor | `Al Gindi, Abraham...` (66), `Al Gindi\nAbraham...` (6) |
| mishna / moed / moed-katan book sponsor | Saka family (9), none (15) |
| mishna / moed / hagiga book sponsor | Mazal bat Adella (20), none (3) |
| mishna / nezikin / bava-batra book sponsor | Franco family (76), none (10) |
| parasha / haftara / shemot / vaera unit name | `Divine Debut and Deja Vu` (1), none (1) |
| mishna / introduction / perek-helek / 10 unit title | `Perek Helek` (1), none (14) |
| neviim_rishonim / melachim1 / 22 unit title | `22` (1), `The Battle at Ramot Gilad...` (1) |
| neviim_rishonim / melachim2 / 23 unit title | `23` (1), `Yoshiyahu's Reformation` (1) |
| mishna / moed / yoma / 1 unit title | none (7), `Additional Preparations for Yom Kippur` (1) |
| mishna series `first` | title `First` (25) or none; sequence 1, 0, 2 or none (about 330 rows) |
| talmud / moed group and shabbat book sequence | 1 and 2 (group); 1, 2 and -3 (book) |

Where a node's rows disagree it keeps the value of the first row in the order the
pages list them (`division, section, unit, part, series, segment` sequence, newest
first, then id), so the pages do not change. Feeds and `/all` print the value of
every row, so they change for the minority rows. The fix is in the data: edit the
minority rows in the admin to match before PR 4 ships, or approve the small change.
The backfill also keeps empty-string versus null exactly as stored (the feeds print
them differently), so it changes nothing there either.

## The pull requests

| # | Title | Acceptance |
|---|---|---|
| 1 | Typing baseline | `mypy --strict` and the new ruff rules pass in CI; pydantic parses the JSON files; no `Any` outside a documented allowlist |
| 2 | Boundaries | packages and `api.py` surfaces in place; import-linter contracts in CI; `models` split by package; golden crawl unchanged |
| 3 | New models, expand migration | tables and idempotent backfill; backfill test against fixture data; golden crawl unchanged |
| 4 | Cut over | read layer on new models; admin on new models; golden crawl unchanged apart from the approved list |
| 5 | Contract | `Class`, `TalmudStudy`, `TalmudSponsor` dropped; docs updated |

Each PR carries browser screenshots (AGENTS.md, `validate-changes`).

## Decisions made

- `mypy` + `django-stubs`; `pydantic` for boundaries; `Any` banned.
- One Django app and one migration history; packages for isolation; `tssite` and `web` keep their names.
- No API, mobile app, background jobs, or stored anonymous progress yet.
- Sponsors can attach at corpus, group, book (sefer/masechet), unit (perek/mishna) and part level.
- Output of every URL and feed is unchanged unless approved; ask before changing any.
