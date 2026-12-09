# The schedule model: lessons, pauses and per-learner pace

Status: proposal for review (issue #339, track C). **No code changes here.** It
specifies what the schedule model must become so the implementation issues that
follow have one thing to build. It extends
[data-model-and-boundaries.md](data-model-and-boundaries.md), which already names
`programs.Track` and `UserSchedule(user, track, pace, start_date)` as "designed, not
built".

## What a schedule is

> A schedule is a function from a **date** to **the lessons a learner studies that
> day**. It is computed from a few stored inputs and never stored itself.

Stored inputs: what to walk (a *track*), when to start, how fast (*pace*), which days
are off (the *calendar* and the learner's *pauses*). Everything else (today's perek,
the calendar view, the feed, the "you are 3 days behind" line) is derived, so two
pages can never disagree.

## How it works today

`tssite.schedules.Schedule(name, start_date)` and `SchedulePause(start_date,
end_date)`. `Schedule.get_classes(until)` takes the first N recordings of
neviim and ketuvim in listing order and gives one to each day from `start_date`,
skipping Shabbat and the days in `skip_days.json`. It belongs to nobody; every
visitor sees every schedule. Checked against a seeded database (Yehoshua, Shofetim
and Shmuel I, with multi-part perakim and a second teacher's recordings). Rows 1 and
2 are **kept on purpose**; rows 3 to 10 are defects:

| # | Behaviour | Why it matters |
|---|---|---|
| 1 | **Kept.** The walk is over canonical **recordings** ("lessons"), one per day. A perek split into parts (Yehoshua 3 and 7 in the seed) takes one day per part, and an introduction is a day of its own. The `TODO` in `_schedule_recordings` to collapse parts is dropped | This is the intended behaviour (decided by Joey). Mishna and Talmud work the same way |
| 2 | **Gap.** Nothing marks a recording as *canonical*. Today every recording in range counts, so a second teacher's class on Shofetim 2 and 3 in the seed takes an extra day each | Only the recordings the site generated for the schedule count; other or new teachers' recordings must not move anyone's dates. Needs a marker (see "What a lesson is") |
| 3 | A pause's end date is **exclusive** for a multi-day pause (`16 → 19` skips 16, 17, 18) but a one-day pause (`start == end`) skips that day. The page shows "Nov 16 – Nov 19" | Ambiguous to the learner; two rules for one field |
| 4 | Pauses that overlap: the second is ignored once the first moves the date past its start (`3→6` then `4→9` skips only 3, 4, 5) | Silently loses the learner's pause |
| 5 | A pause that starts before the schedule's start is ignored (only an exact match on the current day triggers) | Same |
| 6 | A pause with `end < start` **rewinds the walk**: classes repeat (`1, 2, 1, 2, 1, 2`) | Bad input corrupts the schedule |
| 7 | `SchedulePause.schedule` is `on_delete=SET_DEFAULT, default=None` on a non-null column, so **a schedule with pauses cannot be deleted** (`IntegrityError`) | Any "delete my schedule" feature fails |
| 8 | `get_classes` loops over days and walks every pause every day; it works but is the wrong shape for "what is the lesson on date X" or "which date does lesson Y fall on" | Feeds, reminders and the siyum need both directions |
| 9 | `date.today()` in the server's zone; no notion of the learner's time zone or calendar | Israel keeps one-day yom tov, the diaspora two; a learner in Israel is told "no class" on the wrong day |
| 10 | Nothing about pace: always one class a day | See below |

The playlists work (PR #314, `tssite/progress/playlists.py`) already needed a pace
("N a day from a start date", no release on Shabbat or holidays, the owner's time
zone and calendar, a fixed release hour). The learning-together work (PRs #279 and
#289, `docs/together.md`) hangs a `Siyum.schedule` and an optional group schedule off
this model. This spec is the one place that rule is written, so those can call it
instead of each carrying its own copy.

## The model

### Vocabulary

- **Lesson**: one day's worth of study: one **canonical recording**. A perek split
  into parts is several lessons; an introduction is a lesson. A lesson is what the
  catalog's `Lesson` already is. The schedule counts lessons, not perakim.
- **Canonical recording**: a recording the site generated for the schedule. Classes by
  other or new teachers exist and play, but never count toward a schedule's days.
  How they are told apart is an implementation detail for the first issue (a
  `Recording.schedule_canonical` flag, defaulting to what the current listing walks
  today, is the likely answer). Whether a schedule may opt in to other teachers is
  future work, not v1.
- **Unit**: the existing `library.Unit` (a perek, a daf). Used for progress ("I learned
  this perek") and the siyum, not for pacing.
- **Track**: an ordered list of lessons, defined by a rule on the library, e.g.
  "Nach: neviim rishonim through ketuvim, canonical recordings only, introductions
  included".
- **Learning day**: a date that is not Shabbat, not a holiday in the learner's
  calendar and not inside a pause.

### Tables

Additive; names follow the existing design doc.

```
Track(key, title, corpus_range, ordering)            # a few rows, seeded by migration
  e.g. nach (the site's current schedule), later parasha, mishna, daf

LearnerSchedule                                      # replaces Schedule (see migration)
  id            uuid
  owner         FK user, null=True                   # null = the legacy shared schedules
  name          str
  track         FK Track
  start_date    date                                 # on the schedule's fixed UTC-4 clock; first learning day on or after it
  pace          PositiveSmallInteger, default 1      # lessons per learning day, 1..10
  calendar      "diaspora" | "israel"                # which yom tov days are off
  skip_shabbat  bool, default True                   # kept for the future, not shown in v1
  created_at

SchedulePause
  schedule      FK LearnerSchedule, on_delete=CASCADE
  first_day     date                                 # inclusive
  last_day      date                                 # inclusive, CHECK last_day >= first_day
  note          str, blank                           # "Chag", "Travelling"
```

Rules the database enforces: `last_day >= first_day`; `pace` between 1 and 10. Rules
the application enforces on save (and reports plainly): a pause may be entered
overlapping another or starting before the schedule, and is **merged or clipped**, not
rejected (see below); at most 100 pauses per schedule.

Progress ("I learned this") is **not** part of the schedule. `learning.Progress`
(designed) records what a learner finished; the schedule says what was *due*. The
gap between them is the "behind" figure, and the learner chooses what to do about it
(below). The schedule never rewrites itself because someone fell behind.

### Pace

`pace` is a whole number of lessons per learning day, 1 to 10, set per schedule. Not
supported in v1, deliberately: fractions ("a perek every two days"), per-weekday
pace, and a target end date ("finish Nach by Rosh Hashana"). A target end date is
a **calculator in the UI only**: it derives the end date from `pace` (and offers the
`pace` that reaches a date), but nothing stores an end date (decided by Joey). PR #548
(pace) is being aligned to the same rule.

### The calendar

`is_learning_day(day, calendar)` is Shabbat or a pause or a holiday skip, negated.
Holiday skips come from `tssite/schedules/data/skip_days.json`, which today has one
list (the diaspora). The file gets a second list for Israel (one-day yom tov, so the
second day of each holiday is a learning day). Purim and Tisha B'Av are skipped as
today (Purim on the 14th in the diaspora; Shushan Purim is not special in v1).
`hdate` generates both lists in `manage.py generate_skip_days`, as it does now.

### The rules, stated once

1. The schedule's first learning day is the first learning day **on or after**
   `start_date` (so starting on a Shabbat is fine).
2. Each learning day yields the next `pace` lessons of the track, in the track's order
   (as the listing orders them today). One canonical recording is one lesson, so
   multi-part perakim take a day per part and introductions take a day.
3. Pauses are **inclusive** on both ends and are calendar dates in the schedule's
   fixed clock (rule 6); they remove days from the calendar, and the walk resumes
   with the next lesson afterwards. No lesson is skipped or repeated across a pause.
4. Overlapping and out-of-range pauses mean what they say: the set of paused days is
   the union of all the pauses' days. A pause that starts before the schedule starts
   only removes its later days.
5. Past the last lesson the schedule is finished (a *siyum*), not wrapping around.
6. **The schedule's clock is fixed.** A day's lesson is released at **05:00 in New
   York without daylight-saving adjustment, that is always UTC-4** (09:00 UTC,
   summer and winter). A schedule's "today" is the date of `now` at UTC-4 minus five
   hours, so before 05:00 UTC-4 the previous day's lesson is still the current one.
   Shabbat, holidays and pauses are dates on this same clock. The learner's own time
   zone (default UTC-4 where none is set) is **per user** and only changes how times
   are shown and when reminders go out (a later issue); it never moves a lesson to a
   different date.

### The function

The whole model is two pure functions in `tssite/schedules` with no database access,
so they are trivially testable and cheap:

```python
@dataclass(frozen=True)
class Plan:
    start_date: date
    pace: int
    calendar: Calendar            # "diaspora" | "israel"
    paused: frozenset[date]       # the union of all pauses' days (already merged)
    lesson_count: int             # canonical recordings in the track

def lessons_on(plan: Plan, day: date) -> range | None:
    """Indexes of the lessons due on `day`, or None for a day off / before start / after the end."""

def day_of(plan: Plan, lesson_index: int) -> date | None:
    """The date a lesson falls on (for 'when is Shofetim 3?', siyum dates, reminders)."""

def schedule_today(now: datetime) -> date:
    """The schedule's date: `now` at fixed UTC-4, minus the 05:00 release."""

def day_number(plan: Plan, day: date) -> int:
    """Learning days from the start up to and including `day` (0 before the start)."""
```

`day_number` counts learning days with a lookup of the merged `paused` set and a
holiday index (sorted dates), not a loop over every date, so it is `O(pauses +
holidays)` and a schedule that has run for four years costs nothing. The page layer
turns `range` into `Lesson` rows with a single query (catalog API); the recording is
the canonical one. **The view and the feed call these
functions; `Schedule.get_classes` goes away.**

### "I fell behind"

Three honest options, chosen by the learner and never automatic:

| Choice | Effect on the stored inputs |
|---|---|
| **Catch up** | Nothing. The schedule stays; the page lists what is overdue (`due_through(today) − learned`) |
| **Pause it** | Adds a `SchedulePause` for the days away (the form that exists today) |
| **Start over from here** | A new `start_date`/`first lesson` ("resume at Shofetim 3 today"): `offset_lessons` on `LearnerSchedule`, an integer added to the lesson index, **not** a copy of the schedule |

`offset_lessons` (default 0) is the one extra column that choice needs. It also covers
"I already learned Yehoshua, start me at Shofetim".

## Per-learner

- A `LearnerSchedule` belongs to **one user**. The pages that show it are per user, so
  they are **not** `db_page` and are never cached by CloudFront (see
  [architecture.md, Schedules and holidays](../architecture.md#schedules-and-holidays)
  and Accounts: the public pages must be identical for everyone).
- A group or a family (`LearningGroup`, in the learning-together work) points at one
  schedule; members *follow* it with their own progress, and may keep their own pace
  later. v1 gives the group a schedule it owns and members join it; it does not give
  each member a copy.
- The site's current shared schedules (`owner is null`) keep working as public,
  read-only schedules. Existing links `/schedules/<uuid>/` stay valid.
- Anonymous visitors still get no stored schedule. They can build one locally
  (start date, pace) and see it on the page without saving it; saving needs sign-in.
- Limits: 10 schedules per learner, 100 pauses per schedule, `pace` at most 10.

## Migration (works with the previous version's code)

Deploys apply migrations before the new container starts and the old one keeps
serving, so each step must work with the code before it.

1. **Expand** (one deploy): `Track` (seeded with `nach`), the new `LearnerSchedule`
   columns added to the existing `schedules.Schedule` table (`owner` null, `track`
   default `nach`, `pace` default 1, `calendar` default diaspora, `offset_lessons`
   default 0), the canonical marker on `Recording`,
   `SchedulePause.first_day`/`last_day`/`note` filled from `start_date`/`end_date`:
   `last_day = end_date - 1 day` when `end_date > start_date`, else `start_date`. That
   keeps every existing pause skipping exactly the days it skips today. The old
   columns stay.
2. **Switch** (next deploy): the code reads the new columns and the pure functions;
   `get_classes` is deleted. The old columns are written but not read.
3. **Contract** (a later deploy): drop `start_date`/`end_date` on `SchedulePause`,
   fix the foreign key to `CASCADE`.

Existing schedules' dates change only if a non-canonical recording (finding 2) was
counted today. Before the switch, count those per track; if any exist, the switch
deploy moves later days *earlier* and should say so on the schedule page.

## Implementation issues this unblocks

1. The pure functions, `Calendar`, the fixed UTC-4 clock, the Israel list and the
   canonical marker (no schedule models). Tests: the defect rows of the findings
   table as cases, plus property tests (lessons never repeat or skip across any set
   of pauses; `day_of(lessons_on(d)) == d`).
2. The migration and models (expand), then the view/feed switch and deletion of
   `get_classes`.
3. Learner pages: create, pace, pauses, "I fell behind" (needs accounts and
   `Progress`).
4. Feeds and reminders call `lessons_on` (the playlist pacing moves onto the same
   calendar rules).

## Decisions (settled by Joey)

1. **One lesson, one day, canonical recordings only.** The current behaviour is
   right: one day per canonical recording, so a perek in several parts takes one day
   per part, and introductions count. Mishna and Talmud likewise. Recordings by other
   or new teachers do not count. *Future work, not v1:* make this configurable per
   schedule.
2. **Pause end inclusive.** Accepted.
3. **Israel calendar in v1.** Accepted.
4. **Per-member pace in groups.** Deferred; v1 is one shared schedule per group.
5. **Target end date.** `pace` is the stored field; the UI has a calculator that
   derives the end date. No live end-date field.
6. **Clock.** Time zone is per user (default UTC-4); the schedule itself always
   releases at 05:00 New York with no daylight-saving adjustment (UTC-4).
