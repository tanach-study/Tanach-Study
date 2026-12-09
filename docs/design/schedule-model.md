# The schedule model: units, pauses and per-learner pace

Status: proposal for review (issue #339, track C). **No code changes here.** It
specifies what the schedule model must become so the implementation issues that
follow have one thing to build. It extends
[data-model-and-boundaries.md](data-model-and-boundaries.md), which already names
`programs.Track` and `UserSchedule(user, track, pace, start_date)` as "designed, not
built".

## What a schedule is

> A schedule is a function from a **date** to **the units a learner studies that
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
and Shmuel I, with multi-part perakim and a second teacher's recordings):

| # | Behaviour | Why it matters |
|---|---|---|
| 1 | The walk is over **recordings**, not units. Yehoshua 3 and 7 (two parts) and Shofetim 2 and 3 (a second teacher's class) each take **two days**. The code has a `TODO` for it | A learner reads a perek twice, or reads the same perek taught by two people on consecutive days |
| 2 | The walk is also ordered by `series__sequence` first, so a "second series" class sorts away from its perek | Same |
| 3 | A pause's end date is **exclusive** for a multi-day pause (`16 → 19` skips 16, 17, 18) but a one-day pause (`start == end`) skips that day. The page shows "Nov 16 – Nov 19" | Ambiguous to the learner; two rules for one field |
| 4 | Pauses that overlap: the second is ignored once the first moves the date past its start (`3→6` then `4→9` skips only 3, 4, 5) | Silently loses the learner's pause |
| 5 | A pause that starts before the schedule's start is ignored (only an exact match on the current day triggers) | Same |
| 6 | A pause with `end < start` **rewinds the walk**: classes repeat (`1, 2, 1, 2, 1, 2`) | Bad input corrupts the schedule |
| 7 | `SchedulePause.schedule` is `on_delete=SET_DEFAULT, default=None` on a non-null column, so **a schedule with pauses cannot be deleted** (`IntegrityError`) | Any "delete my schedule" feature fails |
| 8 | `get_classes` loops over days and walks every pause every day; it works but is the wrong shape for "what is the unit on date X" or "which date does unit Y fall on" | Feeds, reminders and the siyum need both directions |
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

- **Unit**: the thing a learner finishes: a perek of Nach, a mishna perek, a daf.
  This is the existing `library.Unit`. A unit is learned **once** however many
  recordings it has.
- **Recording**: audio for a unit (or a part of it). Which one the learner hears is a
  *presentation* choice (teacher preference), not part of the schedule.
- **Track**: an ordered list of units, defined by a rule on the library, e.g.
  "Nach: neviim rishonim through ketuvim, no introductions as their own day".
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
  start_date    date                                 # the first learning day on or after this
  pace          PositiveSmallInteger, default 1      # units per learning day, 1..10
  timezone      str (IANA), default "America/New_York"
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

`pace` is a whole number of units per learning day, 1 to 10, set per learner. Not
supported in v1, deliberately: fractions ("a perek every two days"), per-weekday
pace, and a target end date ("finish Nach by Rosh Hashana"). The last one is the most
requested and is a pure derivation from pace (`ceil(remaining_units /
learning_days_left)`), so the UI can offer it and store the resulting integer. If it
turns out learners want it to stay live as they pause, it becomes a second field
later, not a change to this one.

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
2. Each learning day yields the next `pace` units of the track. The units are
   `track.units()`: distinct units in order, one per unit regardless of how many
   recordings it has. Introductions (`unit.slug == "0"`) are part of the next unit's
   day, as the existing `TODO` intends.
3. Pauses are **inclusive** on both ends and in the learner's time zone; they remove
   days from the calendar, and the walk resumes with the next unit afterwards. No unit
   is skipped or repeated across a pause.
4. Overlapping and out-of-range pauses mean what they say: the set of paused days is
   the union of all the pauses' days. A pause that starts before the schedule starts
   only removes its later days.
5. Past the last unit the schedule is finished (a *siyum*), not wrapping around.
6. "Today" is `now` in the schedule's time zone. The day rolls over at local midnight;
   push and email reminders (a later issue) fire at the learner's chosen hour, the
   schedule does not care.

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
    unit_count: int

def units_on(plan: Plan, day: date) -> range | None:
    """Indexes of the units due on `day`, or None for a day off / before start / after the end."""

def day_of(plan: Plan, unit_index: int) -> date | None:
    """The date a unit falls on (for 'when is Shofetim 3?', siyum dates, reminders)."""

def day_number(plan: Plan, day: date) -> int:
    """Learning days from the start up to and including `day` (0 before the start)."""
```

`day_number` counts learning days with a lookup of the merged `paused` set and a
holiday index (sorted dates), not a loop over every date, so it is `O(pauses +
holidays)` and a schedule that has run for four years costs nothing. The page layer
turns `range` into `Unit` rows with a single query (`library` API) and picks the
recording by the learner's teacher preference. **The view and the feed call these
functions; `Schedule.get_classes` goes away.**

### "I fell behind"

Three honest options, chosen by the learner and never automatic:

| Choice | Effect on the stored inputs |
|---|---|
| **Catch up** | Nothing. The schedule stays; the page lists what is overdue (`due_through(today) − learned`) |
| **Pause it** | Adds a `SchedulePause` for the days away (the form that exists today) |
| **Start over from here** | A new `start_date`/`first unit` ("resume at Shofetim 3 today"): `offset_units` on `LearnerSchedule`, an integer added to the unit index, **not** a copy of the schedule |

`offset_units` (default 0) is the one extra column that choice needs. It also covers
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
   default `nach`, `pace` default 1, `timezone`, `calendar`, `offset_units` default 0),
   `SchedulePause.first_day`/`last_day`/`note` filled from `start_date`/`end_date`:
   `last_day = end_date - 1 day` when `end_date > start_date`, else `start_date`. That
   keeps every existing pause skipping exactly the days it skips today. The old
   columns stay.
2. **Switch** (next deploy): the code reads the new columns and the pure functions;
   `get_classes` is deleted. The old columns are written but not read.
3. **Contract** (a later deploy): drop `start_date`/`end_date` on `SchedulePause`,
   fix the foreign key to `CASCADE`.

Existing schedules' dates change by nothing except that same-learner double-count
days (finding 1) now go away, which moves later days *earlier*. That is intended, and
should be mentioned on the schedule page the first time a learner opens it ("two
classes on one perek now count as one day").

## Implementation issues this unblocks

1. The pure functions, `Calendar`, the Israel list and the data fixes (no models).
   Tests: the findings table above as cases, plus property tests (units never repeat
   or skip across any set of pauses; `day_of(units_on(d)) == d`).
2. The migration and models (expand), then the view/feed switch and deletion of
   `get_classes`.
3. Learner pages: create, pace, pauses, "I fell behind" (needs accounts and
   `Progress`).
4. Feeds and reminders call `units_on` (the playlist pacing moves onto the same
   calendar rules).

## Decisions for Joey

1. **One unit, one day.** Is the right rule "a unit is learned once however many
   teachers recorded it"? (Recommended: yes; the learner picks the teacher.) The
   alternative is to keep one day per recording, which is today's behaviour.
2. **Pause end inclusive.** Recommended. It changes how the existing pause form is
   read, and the migration preserves today's days exactly.
3. **Israel calendar in v1?** Recommended: yes, it is one extra list in a file we
   already generate. It cannot be added to existing schedules later without moving
   dates.
4. **Per-member pace in groups.** Defer; v1 is one shared schedule per group.
5. **Target end date.** Offered in the UI as a calculator that sets `pace` (above).
   Say if it should be a live field instead.
