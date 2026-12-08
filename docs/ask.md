# Ask (Release 8, specs 51 and 52)

A learner types a question and gets a short written answer built **only** from
the reviewed transcripts of our own classes, labelled as a summary, with the
real class to listen to at the exact minute and the pesukim it talks about.
When no class answers it, the learner can send it to our teachers (Ask a
teacher, S24; the page and the form are in the next PR).

**Off by default.** `ASK_ENABLED` stays off until Jesse decides which Ask tool to
model it on (D-24) and the AI provider and monthly budget (D-18).

## How an answer is made (`tssite/ask/service.py`)

1. **Rate limit** per visitor (`ASK_RATE_LIMIT_PER_HOUR`, default 20). The key is a
   salted hash of the address, kept in Django's cache, never stored.
2. **Cache**: the same question (normalised, `Question.normalized_hash`) within
   `ASK_CACHE_DAYS` (7) gets the same answer, unless it was reported.
3. **Retrieval** (`retrieve.py`): published `TranscriptChunk`s only. PostgreSQL uses
   the `search_vector` GIN index the migration adds; SQLite scores in Python. A
   passage must reach `ASK_MIN_SCORE` (0.5: half the question's weighted words);
   with none, the result is `no_match`. Ties list Sephardic teachers first.
4. **Writing** (`answer.py`): the model sees only the passages (tagged `[c:id]`) and
   the pesukim they name, and must tag every sentence. The server keeps only the
   sentences tagged with a passage it was given; with none left there is no
   written answer, only Listen links (`kind="listen"`).
5. **Budget**: a paid model is called only while today's spend is under
   `ASK_DAILY_BUDGET_CENTS` (0 by default, so no paid call). Past it, Listen links only.
6. **Pesukim** (`sefaria.py`, J38e): verses a cited passage names ("6:11", "verse
   11", "פסוק י״א") come from our own Tanach text files, with a Sefaria link.

## The model (`providers.py`)

`AnswerModel` is a Protocol. `FakeModel` (`ASK_PROVIDER=fake`, the default) makes
no network call. `OpenAICompatibleModel` (`ASK_PROVIDER=openai`, `ASK_API_KEY`,
`ASK_MODEL`, `ASK_API_BASE`, prices per 1k tokens) speaks the OpenAI-style chat
completions API most providers offer; it refuses to start without a key.

## The passages (`index.py`, `manage.py build_ask_index <folder>`)

Transcripts are cut into ~45-second passages with their times. The command reads
the pilot JSON transcripts (`meta` + `segments`) and matches each to its
recording by the audio file name. They are machine drafts, so they are stored
**hidden** until someone reviews them (C-3): `--publish`, or the admin action.
When Release 7's `Transcript` model (spec 46, N3) is merged, call
`replace_chunks(recording_id, passages, transcript_id=..., published=True)` for
each reviewed transcript; `TranscriptChunk.transcript_id` is already there.

## Personal data

A signed-in learner's questions are linked to the account; deleting the account
removes the link and wipes the text (`wipe_question_texts`).

## Admin

Questions (with their answers), Answers (reported ones to review), the teachers'
queue (`TeacherQuestion`) and the passages (publish or hide).
