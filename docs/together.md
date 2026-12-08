# Learning together: siyumim, weekly goals, groups and family mode (Release 11)

Specs 69, 71 and 72. Everything here is **off by default** and waits on decision
**D-21** (leaderboards on or off by default; child accounts or parent-held child
progress only, COPPA). With every flag off, no page links to these features, their
addresses are 404s and nothing is created.

## The tables (migration `0090_release_11_together`)

In `tssite/progress/together.py`, all owned by a learner and deleted with the account:

| Model | What |
|---|---|
| `LearningGroup` | A chavruta, family, shul or class (the spec's `Group`, renamed so it is not confused with `auth.Group`): owner, optional schedule, invite token, `leaderboard_opt_in`, optional group goal |
| `GroupMember` | A learner in a group: role owner/member/parent/child, `display_name`, `hide_progress`. One per account per group; a parent may also hold several *child* rows |
| `ChildLearned` | A perek a child learned, marked by the parent (family mode; children have no accounts in v1) |
| `WeeklyGoal` | Optional perakim (and minutes) a week |
| `Siyum` | A finished ספר: local date, the name on the certificate, the wording |
| `Device` | A phone or browser for push reminders (spec 70) |

Admin shows them read-only, for support.

## Siyum and weekly goals (spec 71)

- `SIYUM_ENABLED=1`: when "Mark learned" completes every perek of a ספר (since the
  learner's previous siyum of it), `/accounts/progress/learned/` answers with a
  `siyum` object and the page shows a מזל טוב note linking to
  `/accounts/siyum/<id>/`: the certificate (Hebrew date first, the ספר in Hebrew
  and English, the learner's name as they type it, the wording with the Sephardic
  תזכו למצוות first, תם ונשלם). It prints on one page; no pasuk text is printed, so
  no `print_safe` is needed. A gentle line invites a dedication.
- `WEEKLY_GOALS_ENABLED=1`: a "Weekly goal" card on My learning, set with
  `POST /accounts/goals/`. Progress is this week's (Sunday to Shabbat) perakim and
  minutes, the same numbers as the weekly email. A goal is never shown as failed.
- Not done: a siyum for finishing a whole *schedule* (the `Siyum.schedule` column is
  there for it).
