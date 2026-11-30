# Data model, typing and module boundaries

Status: **in progress** (PRs 1 to 4 are written; PR 5 removes the legacy models after PR 4 has been deployed). This is the long-lived spec for the clean-up described in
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
tssite/catalog     what the pages ask: books, perakim and their recordings, teachers lists, as `Lesson` objects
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
  no `api`: only the migrations and the backfill use it, until PR 5 deletes it. `tssite.models` is imported only by Django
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

### Data fixes (migration `0034_fix_legacy_data`)

A normalized model has one value per node, so rows that disagreed about a node had
to be made to agree first. The maintainer chose each value; the migration (which
runs ahead of everything else, matches rows by name and is safe to run twice) makes
the changes. On the 30 Nov dump it changes 546 rows and leaves no real disagreement
(`manage.py backfill_library --report` found 22 nodes before it, 0 after; the 78
that remain differ only by an empty string against a missing value, which the feeds
print differently, so they are kept as stored).

| Node | Before | Now |
|---|---|---|
| mishna corpus sponsor | `A"H` (4,263 rows), `A\"H` (2) | `A"H` |
| torah / bereshit book sponsor | `Al Gindi, Abraham...` (66), `Al Gindi\nAbraham...` (6) | two lines (`\n`) in every row; the parasha page now splits it like the sefer page |
| mishna / introduction group sponsor | Stephanie Sultan (39), Leon & Dorothy Segal (1) | Stephanie Sultan |
| mishna / introduction / perek-helek book sponsor | Stephanie Sultan (14), none (1) | Stephanie Sultan |
| mishna / nezikin / bava-kamma, bava-batra; moed / moed-katan, hagiga book sponsors | set on some rows only | set on all rows |
| mishna / introduction / perek-helek / 10 and moed / yoma / 1 unit titles | on one row, none on the rest | none |
| parasha / haftara / shemot / vaera | a title typed into the unit name of one row | in the title of both rows, name cleared |
| neviim_rishonim / melachim1 / 22 and melachim2 / 23 unit titles | `22` and `23` on one part | the full title on both parts |
| mishna series | sequence 1, 0, 2 or none; title `First` on 25 rows | sequence 1, no title |
| parasha series `second` | name `Second` on about half the rows | on all |
| talmud seder Moed, masechet Shabbat | numbered 1 or 2; 1, 2 or -3 | 2; 1 |

The Parasha Plus series name is printed only by `/all`, so it was filled in, not
dropped. Nothing else prints the other series values.

Pages and feeds that change when it runs (everything else is unchanged):
Bava Kamma, Moed Katan, Hagiga and Bava Batra mishna pages (the sponsor now on every
perek), the eleven Bereshit pages of Parasha Study (two-line sponsor), Parasha Plus
haftara for Shemot (`Parashat Divine Debut and Deja Vu: First Round`), the Melachim
22 and 23 pages and their feed items, and `/all` and the feeds that list those rows.
After that, PR 4's cutover is byte-identical: all 1,757 URLs and `/all` match the
old code on the fixed data (except the two Talmud feeds, which carry a timestamp).

## The pull requests

| # | Title | Acceptance |
|---|---|---|
| 1 | Typing baseline | `mypy --strict` and the new ruff rules pass in CI; pydantic parses the JSON files; no `Any` outside a documented allowlist |
| 2 | Boundaries | packages and `api.py` surfaces in place; import-linter contracts in CI; `models` split by package; golden crawl unchanged |
| 0 | Data fixes | migration `0034_fix_legacy_data`: the old rows agree with each other |
| 3 | New models, expand migration | tables and idempotent backfill; backfill test against fixture data; golden crawl unchanged |
| 4 | Cut over | `Lesson` read layer on the new models; feeds, `/all`, schedules and the admin use them; migration 0037 repeats the backfill; golden crawl unchanged |
| 5 | Contract | `Class`, `TalmudStudy`, `TalmudSponsor` dropped; docs updated |

Each PR carries browser screenshots (AGENTS.md, `validate-changes`).

## Decisions made

- `mypy` + `django-stubs`; `pydantic` for boundaries; `Any` banned.
- One Django app and one migration history; packages for isolation; `tssite` and `web` keep their names.
- No API, mobile app, background jobs, or stored anonymous progress yet.
- Sponsors can attach at corpus, group, book (sefer/masechet), unit (perek/mishna) and part level.
- Output of every URL and feed is unchanged unless approved; ask before changing any.
