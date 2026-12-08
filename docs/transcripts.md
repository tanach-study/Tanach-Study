# Transcripts, search inside the classes, and timings (release 7)

Track B of the launch-week build (specs 46 to 50). Every feature here is **off by
default** behind a setting; merging changes nothing a visitor sees.

## The tables (spec 46, migration `0050_release_7_transcripts`)

All in `tssite/transcripts/` (layer: above `tssite.media`, below `tssite.catalog`;
other packages use `tssite.transcripts.api`). Times are whole milliseconds.

| Model | What it is | Public when |
|---|---|---|
| `Transcript` (one per `Recording`) | pipeline (`sofer`, `ivrit`, `whisper`, `manual`, `fake`), `model_version`, `status` (`machine`, `in_review`, `published`), reviewer and time, `language_mix`, `source_key` (where an import came from), `duration_ms` | `status=published` |
| `TranscriptSegment` | one line of 5 to 15 s: `index`, `start_ms`, `end_ms`, `text`, `language` (`he`, `en`, `mixed`: the player's `dir`), `speaker`, `search_text` (kept in step on save), `verse_ref` (a pasuk quoted in the line) | with its transcript |
| `WordTiming` | one word of a pasuk in a טעמים reading: `reading`, `book`, `chapter`, `verse`, `word_index`, `start_ms`, `end_ms`, `confidence`, `checked`, `aligner` | `checked=True` |
| `PasukMarker` | from `start_ms` the class is on this pasuk; `source` `manual`/`auto`, `status` `suggested`/`confirmed` | `status=confirmed` |
| `RecordingChapter` | a topic from `start_ms`, English and Hebrew titles | `status=published` |
| `ShiurNote` (one per recording) | the five-line note sheet; `drafted_by` | `status=published` |

Indexes: segments by (transcript, index) unique and (transcript, start_ms);
transcripts by status; timings unique per word and by (reading, checked); markers
by (recording, start_ms); chapters by (recording, status). Sized for 10,000
recordings of about 600 lines each. Deleting a recording deletes all of it.

## Importing the pilot transcripts (N3)

```
uv run python manage.py import_transcripts pilot-transcripts-77.jsonl.gz [--dry-run]
```

Takes `.json` files (an object with `meta` and `segments`, or a list of them),
folders of them, or JSON Lines (`.jsonl`, `.jsonl.gz`). `meta.url` is the audio
address; when no recording has it, `meta.section`, `meta.perek` (or `unit`),
`meta.part` and `meta.teacher` find the recording. Every import is
`status=machine`, so **nothing is public** (C-3). Importing again replaces a
machine draft's lines; a transcript someone has moved to `in_review` or
`published` is never touched. Unplaced files are listed and skipped.

**The 77 pilot transcripts are not in the repository**, because the repository
is public and they are unreviewed machine output. They are one 1 MB file,
`pilot-transcripts-77.jsonl.gz` (24,820 lines), which Jesse hands over with the
PR: the 74 Navi lessons of the Dec 7 search pilot (שופטים 21, יהושע 24,
שמואל א 1 to 28, after pasuk snapping and the name glossary) and the 3 lessons
of the library audit's pilot (ישעיהו ו, נח part 1, ברכות א:א). All 77 audio
addresses are in the library audit's inventory, so they match by address. Run
it with `--dry-run` first; on a copy of the inventory it imports all 77 in about
2 s.

## Search inside the classes (N3, GAP-CHECK G2)

`TRANSCRIPT_SEARCH_ENABLED=1` adds **What the teachers said** to `/search/`: the
classes whose transcript has a line with every word of the query, most lines
first, Sephardic teachers first among equals, each with up to three moments.
Each moment links to `<class page>#t=<seconds>&r=<recording id>`, and
`web/static/web/js/seek.js` (loaded only with the flag) scrolls to that player
and sets it to that second; the learner presses play. The fragment never reaches
the server, so the cached page is the same for everyone.

Matching (`tssite/transcripts/search.py`): no vowels or טעמים, lower case,
punctuation off, substring (so גלית also finds וגלית), and the pilot's alias list
(`tssite/transcripts/data/aliases.json`, 69 groups: Goliath / גלית, Gideon /
Gidon / גדעון) so one spelling finds the others. 3 to 30 ms on the 24,820 pilot
lines in SQLite.

Only **published** transcripts are searched. `TRANSCRIPT_SEARCH_DRAFTS_ENABLED=1`
also searches the machine drafts, marked "Machine transcript, not yet checked by
a person": that is decision **C-3**.

## The live transcript player (N4, spec 48)

`TRANSCRIPT_PLAYER_ENABLED=1` turns it on. Only a **published** transcript is
ever served or offered (C-3).

- `GET /transcripts/<recording id>.json`: `{"recording": id, "lines": [[start_ms,
  end_ms, text, language, speaker], ...]}`, and `GET /transcripts/<id>.vtt`
  (WebVTT captions, S10). Both are `db_page` (cached, the same for everyone) and
  404 for a draft, an unknown id or with the flag off. They sit outside the
  language prefix, like the other data addresses.
- Every player whose recording has a published transcript gets ` data-transcript`
  (`{% transcript_attr %}` in `listen_rail.html`, `audio_player.html` and
  `combo_player.html`: one indexed query per player, none with the flag off).
  `web/static/web/js/transcript.js` puts a **Transcript** button under each one.
- The panel (`partials/transcript_panel.html`, in `base.html` only with the flag):
  a 380 px side panel on a wide screen and a bottom sheet on a phone. **Full screen**
  widens it. The lines load only when it is opened. The line being said is
  highlighted by binary search on `timeupdate` and kept in view. Scrolling by
  hand pauses that for 5 s and shows **Back to now**. A tap, Enter or Space on a
  line plays from it, and the live region speaks only then. Lines take `dir` from
  their language (Hebrew rtl, English ltr, mixed auto). The time is ltr at the
  line's logical start. Escape closes it.
- Sefaria's linker, when `SEFARIA_LINKER_ENABLED` is on, is run on the lines after
  they are drawn (not checked against the live linker).
- Checked in Chrome at 1440 px and 390 px against the pilot's שופטים ו (297 lines):
  - the highlighted line matched the audio at 2:00 and followed playback
  - a tap seeked and played
  - Back to now appeared after a manual scroll
  - no script errors
- Not done: a `<track kind="captions">` on video. The site has no `<video>` of its
  own, only YouTube embeds, which take no outside captions. The VTT is there
  for the podcast feeds (b-05) and any later player.

## The transcription pipeline (N5, spec 47 first half)

`tssite/transcripts/pipeline.py` puts every transcriber behind one interface,
`Transcriber.transcribe(job) -> Result`, and `store()` writes the result as a
hidden machine draft (`status=machine`). Nothing here publishes; a person does
that from the review screen (C-3). `store()` never replaces a transcript that
is in review or published, and replaces a machine draft only with `--replace`.

| `--pipeline` | What runs | Needs | Cost |
|---|---|---|---|
| `ivrit` (default) | ivrit.ai's Hebrew Whisper (`whisper-large-v3-turbo-ct2`, Apache-2.0) through faster-whisper, on our own machine | `TRANSCRIBE_WHISPER_MODEL_DIR` (a model folder already on disk; never downloaded by the code) and `faster-whisper` installed on the job host | $0 (CPU time) |
| `whisper` | the same code with OpenAI's Whisper weights | the same | $0 |
| `sofer` | Sofer.ai's API (`https://api.sofer.ai/v1/transcriptions/`) | `SOFER_API_KEY` **and** `SOFER_DATA_TERMS_APPROVED=True` (D-4, D-5) | $1.50 per audio hour (model v1) |
| `fake` | three fixed lines | nothing | $0 |

Without its key or model folder a transcriber refuses with `NotConfigured`
before it fetches anything, so no outside call happens by accident. There is
no AI drafting here and no other vendor (D-18).

```
python manage.py transcribe --sefer shofetim --dry-run      # hours and outside cost, nothing run
python manage.py transcribe --recording 31 --pipeline ivrit
python manage.py transcribe --sefer yeshayahu --skip-existing --limit 20
```

Settings: `TRANSCRIBE_WHISPER_MODEL_DIR`, `TRANSCRIBE_THREADS` (4),
`SOFER_API_KEY`, `SOFER_DATA_TERMS_APPROVED` (off). The command runs on a job
host, never in a web request.

Notes from running it for real on this box (Dec 8, 2026): ישעיהו ו (11.7
minutes) took 2 minutes on 4 CPU threads and matched the pilot's text. The
adapter decodes audio with ffmpeg when it is installed, because faster-whisper
1.2.1's own decoder fails with PyAV 19. Leave `--prompt` empty unless it has
been tested on that teacher: an English-heavy prompt turned that class into
mixed-script nonsense.

Pilot comparison (spec 47's question): ivrit turbo on CPU did 74 classes (24.9
hours of audio) in 242 CPU-minutes, about 0.15 of real time, for $0. Sofer.ai
has not been run: it waits for Jesse's D-4/D-5 approval and a key. The
estimate is $1.50 an hour, about $7.50 for Shofetim's 5 hours. Word error
rate has not been measured for either one. That needs a few reviewed
transcripts to compare against.

## The review screen (N6, spec 47 second half)

Admin → Transcripts → **Review** (`/admin/tssite/transcript/review/`), only
when `TRANSCRIPT_REVIEW_ENABLED` is on. Like the rest of /admin/ it is staff
only and never cached.

- The list shows machine drafts first, with tabs for each status and a sefer
  filter.
- The screen has the audio at the top. It follows playback and highlights the
  current line, and there is a speed control.
  - Each line has its start and end, its text (`dir=auto`), a speaker and the
    pasuk it quotes (`6:11`).
  - Lines can be split at the cursor, merged with the next one, or deleted.
  - Keys: Alt+K play/pause, Alt+J/L ±5 s, Alt+Enter play this line,
    Alt+↑/↓ move, Alt+T "this line starts now", Alt+S split, Alt+M merge,
    Ctrl/⌘+S save.
- **Save** sends every line back as JSON. `tssite.transcripts.review` checks
  them: text in every line, end after start, starts in order, and the pasuk
  written like 6:11. It then replaces the lines in one transaction.
  - A machine draft becomes **in review**, so the pipeline never writes over
    it again.
  - If someone else saved after you opened the page, it refuses (409) instead
    of overwriting their work.
- **Publish** makes the transcript public: player, search, captions and feeds.
  It records who published and when. **Unpublish** takes it back to in
  review.
  - Only members of the **Transcript reviewers** group, or a superuser, can
    publish, unpublish or change a published transcript. Decision C-3 is who
    goes in that group; until then it is empty.
  - Any staff member can correct drafts.

## Follow the pasuk, chapters and note sheets (N7, spec 49)

**Pasuk markers** (`tssite/transcripts/markers.py`) say "from this moment of
the class the teacher is on this pasuk". Pages show only confirmed markers.
- In the review screen, under *Pasuk markers*:
  - **Mark pasuk here** saves the perek and pasuk at the audio's current time.
    A reviewer's marker is confirmed straight away; anyone else's is a
    suggestion.
  - **Suggest from the transcript** adds suggestions from lines the import
    matched to a pasuk (`verse_ref`) and from lines that name one ("pasuk 11",
    "verse 11", "פסוק יא", "בפסוק כג"). Repeats within a minute are dropped.
  - A reviewer confirms markers one at a time or with **Confirm all**.
- `manage.py suggest_markers --sefer shofetim` does the suggesting in bulk.
  On the pilot's שופטים ו it found 32 markers, 6:1 to 6:40.
- With `PASUK_FOLLOW_ENABLED` on:
  - `pasuk-follow.js` fetches `/transcripts/<id>/markers.json` on a
    recording's first play. The file is cached and the same for everyone; a
    404 means the recording has no markers.
  - It adds a **Follow the pasuk** button under the player.
  - It highlights the pasuk the teacher is on and scrolls to it gently. It
    holds off while the listener is scrolling and respects reduced motion.

**Chapters** are a class's topics for podcast apps. They are edited in the
review screen, saved as drafts, and published by a reviewer.
`/transcripts/<id>/chapters.json` serves the published ones in the
Podcasting 2.0 JSON chapters format. Titles are the English with the Hebrew in
parentheses, because many podcast apps render right-to-left text badly.

**The note sheet** is five short lines.
- "Draft from chapters" (or `manage.py draft_notes --drafter outline`) builds
  it from the chapters and confirmed markers with no AI.
- The drafter sits behind the `NoteDrafter` interface. An AI drafter waits for
  D-18.
- A published note is never overwritten by a draft.

**Feeds.** With `PODCAST_CHAPTERS_ENABLED` on, the three program podcasts and
the Tanach Study podcast gain:
- `podcast:chapters` on episodes with published chapters
- `podcast:transcript` (the `.vtt`) on episodes with a published transcript.
  This also needs `TRANSCRIPT_PLAYER_ENABLED`, which serves the captions.
- the published note in the episode description

The `xmlns:podcast` namespace is declared only when some episode uses it. A
feed with nothing published is byte for byte what it was before; a test
checks this.

## Word by word with the טעמים (N8, spec 50)

**Word timings** (`WordTiming`, `tssite/transcripts/align.py`) say when each
word of a pasuk is read in a טעמים reading.
- The table stays **empty until an alignment job runs** (D-33: recordings to
  align; O-9: the job host).
- Pages use only rows a person marked **checked** (Admin → Word timings →
  Mark checked). Rows from the stub aligner can never be checked.

How words are counted (`word_index`, zero-based within the pasuk) is the rule
in `tssite.transcripts.text.verse_words`, and `word-follow.js` counts the
same way:
- Words are split on white space, so a **maqaf pair is one word**
  (כָּל־הָעָם). A paseq or sof pasuk stays with its word.
- A lone ׀, פ or ס is not a word, and neither is a bracketed note.
- In the תיקון's plain column the maqaf is a space, so one word covers its
  pieces there.

**Getting timings in.** Use `manage.py align_teamim`:
- `--from-json FILE` imports timings from an aligner run on the job host.
  The file looks like this:
  ```json
  {"reading": 12, "aligner": "mfa-he",
   "words": [[6, 1, 0, 0, 420, 0.93], [6, 1, 1, 420, 910, null]]}
  ```
  Each row is `[chapter, verse, word_index, start_ms, end_ms, confidence or null]`.
  - Every word is checked against the text, and the file is refused if one
    doesn't exist.
  - The rows are written unchecked. Words already checked keep their checked
    timing.
  - Add `--dry-run` to check a file without writing it.
- `--aligner stub --sefer shofetim` spreads the words evenly, to try the page
  and the format.
- Do Sephardic readers first: the תיקון lists them first, and the
  `tradition_rank` order applies.

**On the page** (`TEAMIM_WORD_FOLLOW_ENABLED`):
- Every טעמים player carries `data-teamim-reading`: the perek page's Listen
  rail and, new, a **Listen along** player on the תיקון for a chosen part.
- On first play, `word-follow.js` fetches `/teamim/<reading>/timings.json`.
  It contains checked timings only, is cached for everyone, and is a 404 when
  there are none.
- It lights up the word being read in the perek text and in both תיקון
  columns, and scrolls to the pasuk.
- It uses the CSS Custom Highlight API over ranges of the page's own text
  nodes, as Sefaria does (Sefaria PR #4244). No span goes inside the text, so
  the טעמים on/off switch keeps working; the ranges are rebuilt when that
  switch rewrites the text.
- It updates on `requestAnimationFrame`, not `timeupdate`.
- A browser without highlights gets the whole pasuk.

**Not done:**
- The continuous player (`/tanach-study/teamim/`) shows no text while
  playing, so it has nothing to light up.
- A real aligner. ivrit.ai or another forced aligner on the job host is O-9;
  its output goes in through `--from-json`.
- A pasuk-level fallback for readings with no word timings: the readings
  have no verse start times either.
