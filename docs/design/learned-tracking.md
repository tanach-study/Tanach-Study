# Marking a perek learned from playback

Status: agreed design, not yet built; today a learner taps **Mark learned**
on the perek page.

## Why

A learner who listened to a whole perek should not also have to tap a button.
Playback is already visible to the page, so the site can notice it and mark the
perek learned for them, while the button stays for everything the player cannot
see.

## 1. The rule

A perek is **auto-marked learned** when a signed-in learner has *listened* to
it, not just opened it:

- **Heard time, not position.** The page counts seconds of real playback
  (wall-clock while the audio is playing, at any speed), the same figure the
  position saver already tracks as "listened". Dragging the slider to the end
  adds nothing.
- **Threshold.** Heard time of at least **90% of the recording's duration**,
  and the playhead has reached the last 5% at least once. Both are needed so
  that skipping ahead cannot finish a perek and idling cannot either. (The
  95%-finished test used to hide the "continue" card is a different question,
  "is there anything left to resume", and keeps its own constant.)
- **Perakim with several parts or teachers.** A perek (a `Unit`) has one mark.
  A class split into parts (the unit's `Part` rows, A, B, ...) earns it when
  **every part** has been heard to the threshold. Separate recordings of the
  same part by different teachers are alternatives: completing **any one** of a
  part's recordings completes that part. To keep the backend simple, each
  recording carries one flag, "completed since the last mark", set when that
  recording passes the threshold. After a save sets a flag, one query checks
  that every part of the unit has a flagged recording; if so the mark is made
  and the unit's flags are cleared in the same transaction. There is no
  per-part progress table and no timers.
- **Skipping and seeking.** Heard time is capped per save (a stale tab or
  scripted client cannot add more than a few minutes per request), and seeking
  never adds time. Slowing down or speeding up is fine.
- **Replays.** Each full listening after a mark counts again ("Learned 3×"),
  as an explicit tap does today. A new listening starts when the playhead
  returns to the first 10% after the previous mark, so one long session on
  repeat does not mark every few minutes.
- **Signed out.** Nothing is recorded and no request is made. Listening before
  signing in does not count retroactively.
- **Reading without audio.** Never auto-marks. The text viewer does not track
  scrolling; reading is marked with the button.
- **Feedback.** On auto-marking the page shows the same toast as the button
  ("Marked learned. Undo"), so it is never silent.

## 2. The button stays, as a secondary action

Keep **Mark learned** on the perek page for what playback cannot show:

- reading the perek, or learning it from a book or in a shiur;
- listening somewhere else (a podcast app, the car, a download);
- **correction**: Undo, and marking a perek the learner finished before they
  joined.

Once auto-marking exists the button is quieter (a text link beside the count
rather than a primary pill), and it does not appear to demand a tap after a
perek has just been auto-marked.

## 3. Data and how it builds on the position saver

The position saver (RecordingPosition, `position.js`) already posts the
learner's place and seconds listened to a recording every 15 seconds, on pause
and on close. Auto-marking is a server-side decision on those saves:

- `RecordingPosition` gains `heard_seconds` (total heard time since the last
  mark of this recording; reset to 0 when a mark is made) and
  `reached_end` (the playhead has been in the last 5%).
- The save handler adds the (capped) listened seconds to `heard_seconds`, and
  when the rule above is met it calls the existing `mark_learned` for that
  recording's perek, then resets the two fields. The browser does not decide;
  it only reports.
- `UnitCompletion` is unchanged except for a new `source` column
  (`"button"` or `"playback"`, default `"button"`) so the two can be told
  apart in later reports. Migration `0039_perek_learned` stays as it is; the
  addition is a later, additive migration. Code from before the migration keeps
  working because the new columns have defaults.
- The save response returns the perek's updated count when a mark was made, so
  the pill and toast update without another request.

## 4. Privacy and edge cases

- Per-learner rows only; deleted with the account; never on a cached page.
  No new data is collected beyond what the position saver already stores.
- Marks from playback happen only for the signed-in user's own session; the
  endpoint is CSRF-protected and rate-limited by the per-save cap.
- A shared device: whoever is signed in gets the mark. Undo is one tap.
- Two tabs or devices playing the same recording each add heard time; the
  mark is made once because `heard_seconds` is reset in the same transaction.
- Very short recordings (under a minute) are never auto-marked.
- Streaks count a day once a mark or a minute of listening exists, so
  auto-marking changes no streak rule.

## 5. Decided and out of scope

- **Repeats count again.** Every full listening after a mark adds one more
  ("Learned 3×"); see the replay rule above.
- **No setting to switch auto-marking off.** It is part of how Mark learned
  works for a signed-in learner; Undo covers a mistaken mark.
- **Reading never auto-marks.** Only playback does. Reading a perek is marked
  with the button.
