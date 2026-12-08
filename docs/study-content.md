# Study content (Track D): notes, discussion, recap and review, quizzes, games

Everything here ships **off**. Each part has its own setting (env var, `1` to turn on):

| Setting | What it turns on | Waits on |
|---|---|---|
| `NOTES_ENABLED` | Notes and highlights on the perek text, My notes, `/accounts/notes/*` (spec 56) | Jesse tries it on staging |
| `PRINT_CENTER_ENABLED` | Printouts, including "print my notes" and the week's Shabbat-table sheet | D-17 (שמות הקודש table) |
| `DISCUSSION_ENABLED` | Discuss tab on the perek page, Shabbat-table questions in the Friday email and week printout (spec 64) | D-18, C-15 |
| `REVIEW_ENABLED` | Recap and flashcards after "Mark learned", review at +7 and +30 days, the Today card, `/accounts/review/` (spec 62) | D-18 |
| `QUIZZES_ENABLED` | `/quizzes/`, the perek page's quiz link, `/accounts/quizzes/attempt/` (spec 63) | D-26 |
| `GAMES_ENABLED` | `/games/` (who said it, put in order, speed round) (spec 77) | D-26 |
| `CHIDON_TRACK_ENABLED` | The Chidon 2027 prep tracks (middle and high school) and their game scopes | D-26, a person checks `tssite/schedules/data/chidon_2027.json` |
| `AI_DRAFTING_PROVIDER` | `""` (none) or `fake` (offline). No real provider exists yet | D-18 |
| `AI_DRAFTING_MAX_PER_RUN` | The most provider requests one drafting command may make (default 50) | D-18 |

Only **published** content ever shows. Drafts wait in the admin, and **I reviewed these: publish them** stamps who reviewed them and when (C-15).

Commands (all write drafts only):

```bash
AI_DRAFTING_PROVIDER=fake uv run python manage.py draft_prompts shofetim 6 [--dry-run]
AI_DRAFTING_PROVIDER=fake uv run python manage.py draft_recaps shofetim 6 [--dry-run]
uv run python manage.py import_quiz web/testdata/quiz-shofetim-6.json [--dry-run]   # JSON or CSV
```

Nothing here sends or prompts on שבת or יום טוב. The Shabbat-table questions ride on the Friday daily email only. The Today review card hides on rest days, and review dates move to the next learning day.
