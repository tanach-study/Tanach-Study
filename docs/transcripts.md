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
