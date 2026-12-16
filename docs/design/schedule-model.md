# The schedule model: lessons, pauses and per-learner pace

Status: proposal for review (issue #339, track C). This document is a design only;
it changes no code. It specifies the schedule model so that the implementation
issues listed at the end have one thing to build. It extends
[data-model-and-boundaries.md](data-model-and-boundaries.md), which names
`programs.Track` and `UserSchedule(user, track, pace, start_date)` as designed but
not built.

## What a schedule is

> A schedule is a function from a **date** to **the lessons a learner studies that
> day**. It is computed from a few stored inputs and is never stored itself.

Stored inputs: what to walk (a *track*), what the learner has already learned
(*exclusions*), when to start, how fast (*pace*), and which days are off (the
*calendar* and the learner's *pauses*). Everything else (today's perek, the calendar
view, the feed, the "you are 3 days behind" line) is derived, so two pages cannot
disagree.

## Current implementation

`tssite.schedules.Schedule(name, start_date)` and `SchedulePause(start_date,
end_date)`. `Schedule.get_classes(until)` takes the first N recordings of neviim and
ketuvim in listing order and gives one to each day from `start_date`, skipping Shabbat
and the days in `skip_days.json`. A schedule belongs to nobody; every visitor sees
every schedule. The table lists what the code does, checked against a seeded database
(Yehoshua, Shofetim and Shmuel I, with multi-part perakim and a second teacher's
recordings), and what this design does about it.

| # | Behaviour | Design |
|---|---|---|
| 1 | One day per recording. A perek in several parts (Yehoshua 3 and 7 in the seed) takes a day per part, and an introduction takes a day | The same. A *lesson* is one recording target, and the schedule counts lessons (see Vocabulary) |
| 2 | Every `Recording` in range counts, so a second teacher's recording of Shofetim 2 and 3 added two days to the seeded schedule | Classes from other teachers are not `Recording` rows; they are external links the schedule never reads (see External classes) |
| 3 | A multi-day pause's end date is exclusive (`16 → 19` skips 16, 17, 18) but a one-day pause (`start == end`) skips that day, and the page shows "Nov 16 – Nov 19" | Both ends are inclusive |
| 4 | Overlapping pauses: the second is ignored once the first has moved the date past its start | Overlap is a validation error |
| 5 | A pause that starts before the schedule starts is ignored | A validation error |
| 6 | A pause with `end < start` rewinds the walk, so classes repeat (`1, 2, 1, 2, 1, 2`) | A validation error, and a database check |
| 7 | `SchedulePause.schedule` is `SET_DEFAULT` with `default=None` on a non-null column, so a schedule that has pauses cannot be deleted | `CASCADE`, and the delete screen says how many pauses go with it |
| 8 | `get_classes` scans every day from the start and tests every pause on each one | Pure functions that answer "which lessons on this date" and "which date for this lesson" directly (see The functions) |
| 9 | `date.today()` in the server's zone; one list of holidays | A fixed release clock and a calendar choice (see Rules) |
| 10 | Always one class a day | A per-schedule `pace` |

The playlist pacing (PR #314, `tssite/progress/playlists.py`) and the
learning-together work (PRs #279 and #289, `docs/together.md`, which hangs a
`Siyum.schedule` and a group schedule off this model) need the same day arithmetic.
This document is the one place it is written, so they call it instead of each carrying
a copy.

## The model

### Vocabulary

- **Lesson**: one day's worth of study at pace 1. One lesson is one recording target
  (a `library.Part`) that has a recording. A perek in several parts is several
  lessons, an introduction is a lesson, and Mishna and Talmud work the same way. This
  is what the catalog's `Lesson` already is. The schedule counts lessons, not perakim.
- **Unit**: a `library.Unit` (a perek, a daf). Progress ("I learned this perek") and
  the siyum use units; pacing does not.
- **Track**: an ordered list of lessons defined by a rule on the library, such as
  "Nach: neviim rishonim through ketuvim, introductions included". The order is the
  library's listing order (corpus, group, book, unit, part).
- **Learning day**: a date that is not Shabbat, not a holiday in the schedule's
  calendar and not inside a pause.

### External classes

Classes by teachers outside the site are links, not recordings. They live in
`resources.ExternalLink(passage, site, url, synopsis)` from the data model design: a
separate table that points at a passage and has no relation to `Recording`.
A track is built from `Recording` rows only, so no external link can change a
schedule's dates, and adding one needs no schedule logic. Linking to an external
teacher never touches `Recording`, and no flag is needed on it.

One invariant keeps the count honest: a `Part` has one `Recording` in a track. If a
part ever has more (a re-recording), the track uses the one with the lowest series
sequence, then the lowest id, so a second recording never adds a day. A test checks
the invariant against the data; the migration reports any part that breaks it.

### Tables

Additive; names follow the data model design.

```
Track(key, title, corpus_range, ordering)             # a few rows, seeded by migration
  e.g. nach (the site's current schedule); later parasha, mishna, daf

LearnerSchedule                                       # the existing Schedule table, extended
  id            uuid
  owner         FK user, null=True                    # null: the existing shared schedules
  name          str
  track         FK Track
  start_date    date                                  # on the fixed UTC-4 clock; the first learning day on or after it
  pace          PositiveSmallInteger, default 1       # lessons per learning day, 1..10
  calendar      "diaspora" | "israel"                 # which yom tov days are off
  created_at

SchedulePause
  schedule      FK LearnerSchedule, on_delete=CASCADE
  first_day     date                                  # inclusive
  last_day      date                                  # inclusive; one day means first_day == last_day
  note          str, blank                            # "Chag", "Travelling"

ScheduleExclusion                                     # lessons the schedule skips because they are already learned
  schedule      FK LearnerSchedule, on_delete=CASCADE
  book          FK library.Book
  first_unit    FK library.Unit, null=True            # null with last_unit null: the whole book
  last_unit     FK library.Unit, null=True
```

Database checks: `last_day >= first_day`; `pace` between 1 and 10. Application
validation (model `clean()`, which every form calls, and which the schedule's own
`clean()` runs again when its start date changes):

- A pause may not overlap another pause on the same schedule. Pauses may cover
  Shabbat and holidays.
- A pause may not start before the schedule's start date.
- `last_day` may not be before `first_day`.
- Exclusions may not overlap; `first_unit` and `last_unit` belong to `book` and are in
  order.
- At most 10 schedules per learner, 100 pauses and 50 exclusions per schedule.

Overlap is checked in Python, not with a PostgreSQL exclusion constraint, because CI
runs on SQLite. Errors read as plain sentences: "This pause overlaps the one from
Nov 16 to Nov 19."

Deleting a schedule deletes its pauses and exclusions (`CASCADE`). The delete screen
counts them first: "This will also delete 3 pauses and 1 already-learned section."

Progress ("I learned this") is not part of the schedule. `learning.Progress`
(designed) records what a learner finished; the schedule says what was due. The gap
is the "behind" figure, and the learner decides what to do about it (below). A
schedule never rewrites itself because someone fell behind.

### Already learned: exclusions

A learner who has already learned part of the track tells the schedule so, and those
lessons are left out of the walk; later lessons move up. An exclusion is a whole book
("I learned Yehoshua") or a run of units in one book ("Shofetim 1 to 12"). Because
exclusions are a set, not a prefix, they cover a sefer or perek anywhere in the
track: Shofetim skipped while Yehoshua and Shmuel stay in, or the middle of a sefer.
"Start at Shofetim 3" is the exclusion of Yehoshua and Shofetim 1 to 2.

Exclusions are chosen when the schedule is created, or by "start over from here"
(below), which also sets the start date to today. They are not edited in the middle
of a running schedule, because changing the set re-dates every later lesson; the
form says so. The learner's progress can pre-fill the choices, but exclusions are
their own stored input so the schedule stays a function of its inputs alone.

### Pace

`pace` is a whole number of lessons per learning day, 1 to 10, set per schedule.
Fractions ("a perek every two days"), per-weekday pace and a stored target end date
are outside this design. A target end date is a calculator in the UI: it derives the
end date from `pace` and offers the `pace` that reaches a chosen date, and nothing
stores an end date. PR #548 (pace) uses the same rules.

### Rules

1. The schedule's first learning day is the first learning day **on or after**
   `start_date`, so a start on Shabbat is fine.
2. Each learning day yields the next `pace` lessons of the track, in the track's
   order, with the exclusions left out. One lesson is one recording target, so
   multi-part perakim take a day per part and introductions take a day.
3. Pauses are inclusive on both ends and are calendar dates on the schedule's clock
   (rule 6). They remove days from the calendar and the walk resumes with the next
   lesson. No lesson is skipped or repeated across a pause.
4. Holidays follow the schedule's calendar. `tssite/schedules/data/skip_days.json`
   gets a second list for Israel (one-day yom tov, so the second day of each holiday
   is a learning day); `manage.py generate_skip_days` writes both from `hdate`.
   Purim and Tisha B'Av are skipped as they are today (Purim on the 14th; Shushan
   Purim is not special).
5. Past the last lesson the schedule is finished (a *siyum*); it does not wrap around.
6. **The schedule's clock is fixed.** A day's lesson is released at 05:00 New York
   time **without daylight-saving adjustment, that is always UTC-4** (09:00 UTC all
   year). A schedule's "today" is the date of `now` at UTC-4 minus five hours, so
   before 05:00 UTC-4 the previous day's lesson is still current. Shabbat, holidays
   and pauses are dates on this clock.

### The functions

The arithmetic is a few pure functions in `tssite/schedules` with no database
access. A schedule is turned into a frozen `Plan` once per request:

```python
@dataclass(frozen=True)
class Plan:
    start_date: date
    pace: int
    calendar: Calendar            # "diaspora" | "israel"
    paused: frozenset[date]       # the union of every pause's days
    lesson_count: int             # lessons in the track after exclusions

def schedule_today(now: datetime) -> date:
    """The schedule's date: `now` at fixed UTC-4, minus the 05:00 release."""

def lessons_on(plan: Plan, day: date) -> range | None:
    """Indexes of the lessons due on `day`; None on a day off, before the start or after the end."""

def day_of(plan: Plan, lesson_index: int) -> date | None:
    """The date a lesson falls on, for "when is Shofetim 3?", siyum dates and reminders."""

def window(plan: Plan, first: date, last: date) -> dict[date, range]:
    """The lessons due on each learning day from `first` to `last`; the calendar and list views."""

def day_number(plan: Plan, day: date) -> int:
    """Learning days from the start through `day` (0 before the start)."""
```

One loader turns indexes into catalog lessons with a single query, so the pure
arithmetic and the database stay apart:

```python
def scheduled_lessons(schedule: Schedule, first: date, last: date) -> list[ScheduledDay]:
    """`ScheduledDay(date: date, lessons: list[Lesson])` for each learning day in the window."""
```

The reasons for this shape: every caller starts from either a date (the page, the
feed, a reminder) or a lesson (a siyum date, "when is Shofetim 3"), and each is one
call instead of a scan from the start. A page needs a window, not the whole history.
The functions work from sorted off-days (holidays and paused days are sets; Shabbats
are arithmetic), so a schedule four years old costs the same as a new one. Because
they take no database, the tests can run every rule exhaustively: lessons never
repeat or skip across any set of pauses, and `day_of(lessons_on(d)[0]) == d`. The
views and the feed call these functions, and `Schedule.get_classes` is deleted.

### "I fell behind"

Three options, chosen by the learner and never automatic:

| Choice | Effect on the stored inputs |
|---|---|
| **Catch up** | Nothing. The schedule stays; the page lists what is overdue (lessons due through today that are not learned) |
| **Pause it** | Adds a `SchedulePause` for the days away |
| **Start over from here** | Sets `start_date` to today and adds exclusions for everything before the lesson the learner picks ("resume at Shofetim 3 today") |

## Per-learner

- A `LearnerSchedule` belongs to one user. The pages that show it are per user, so
  they are not wrapped in `db_page` and CloudFront never caches them (see
  [architecture.md](../architecture.md#schedules-and-holidays) and Accounts: the
  public pages are identical for everyone).
- A group or family (`LearningGroup`, in the learning-together work) points at one
  schedule. Members follow it with their own progress. The group owns the schedule and
  members join it; each member does not get a copy, and per-member pace is outside
  this design.
- The existing shared schedules (`owner` null) keep working as public, read-only
  schedules, and their `/schedules/<uuid>/` links stay valid.
- Anonymous visitors have no stored schedule. They can build one on the page (start
  date, pace, exclusions) without saving it; saving needs sign-in.

## Migration

A deploy applies migrations before the new container starts while the old one keeps
serving, so each step works with the code before it.

1. **Expand** (one deploy): add `Track` (seeded with `nach`), the new columns on the
   existing `Schedule` table (`owner` null, `track` `nach`, `pace` 1, `calendar`
   diaspora), `ScheduleExclusion`, and `SchedulePause.first_day`, `last_day` and
   `note`. The pause backfill keeps every valid pause skipping the days it skips
   today: `last_day = end_date − 1 day` when `end_date > start_date`, else
   `start_date`. Pauses that break the new rules are normalised and listed in the
   migration output: overlapping pauses are merged, a pause before the schedule's
   start is clipped to it (dropped if it ends before the start), and an
   `end < start` pause becomes one day. The foreign key's `on_delete` becomes
   `CASCADE`; Django enforces it, so it needs no schema change. The migration also
   reports any part with more than one recording in a track.
2. **Switch** (next deploy): the code reads the new columns and the pure functions
   and `get_classes` is deleted. The old pause columns are written but not read.
3. **Contract** (a later deploy): drop `SchedulePause.start_date` and `end_date`.

Existing schedules' dates change only where today's code counted a second recording
of a part; the migration report names those schedules.

## Implementation issues

1. The pure functions, `Calendar`, the fixed UTC-4 clock and the Israel holiday list
   (no schedule models). Tests: the table above as cases, plus the properties under
   The functions.
2. The migration and models (expand), pause and exclusion validation, then the
   page and feed switch and the deletion of `get_classes`.
3. Learner pages: create, pace with the end-date calculator, exclusions, pauses,
   delete with the cascade count, "I fell behind" (needs accounts and `Progress`).
4. Feeds and reminders call `lessons_on`; the playlist pacing moves onto the same
   calendar rules.
5. A per-user time zone setting (default UTC-4). Scope: a user preference that changes
   how times are shown and when reminders go out; it never moves a lesson to another
   date, because the 05:00 UTC-4 release stays.

## Open questions

1. **External classes.** The proposal is `ExternalLink` (a separate table, never read
   by a track) and no flag on `Recording`. Approve, or name another home for them.
2. **Exclusions.** The proposal is the `ScheduleExclusion` table above, fixed when
   the schedule is created or restarted. The alternative is to compute them live from
   `Progress`, which would re-date a running schedule every time the learner marks a
   perek.
3. **The functions.** The proposal is the signatures above (`lessons_on`, `day_of`,
   `window`, `day_number`, and one loader). Say if a caller needs a different shape.
