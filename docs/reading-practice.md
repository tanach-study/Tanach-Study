# Reading practice and the challenge (spec 74)

Off until `READING_PRACTICE_ENABLED` (decision **D-20**).

- `GET /accounts/practice/<sefer>/<perek>/`: the pesukim with ניקוד and טעמים,
  the טעמים readings to follow (Sephardic readers first, Ashkenazic second), a
  recorder (`recorder.js`, MediaRecorder; the microphone is asked for only when
  Record is tapped), and the learner's recent tries. Private, never cached.
- `POST /accounts/practice/attempt/`: one recording (at most
  `PRACTICE_MAX_UPLOAD_BYTES`, audio types only, `PRACTICE_DAILY_LIMIT` a day).
  Answers JSON: score, headline, what went well (always first) and at most three
  words to work on, shown right to left.

## Scoring

Behind the `Scorer` protocol (`tssite/progress/practice.py`):

| `PRACTICE_SCORER` | What it does |
| --- | --- |
| `own` (default) | our scorer: each word's share of the reading time against the reference reading's, aligned with DTW, with a floor of 55 so it stays encouraging. Needs spec 47's forced aligner (`Aligner`), which is not built yet, so until then the page says scoring is not on. |
| `roborebbe` | a stub until Jesse OKs contacting RoboRebbe (D-20). |

Tests use `FakeScorer`.

## Recordings are private

- With `PRACTICE_AUDIO_BUCKET` empty (the default) a recording is scored and
  thrown away; only the score and feedback are kept.
- With a bucket set, recordings go to that **private** bucket (O-14: no public
  access, no CloudFront, SSE on; the app role needs `s3:PutObject` and
  `s3:DeleteObject`). `manage.py prune_practice_audio` (daily) deletes them after
  `PRACTICE_AUDIO_DAYS` (30) and deletes those of deleted accounts.

## Infra (Joey)

- O-12: CloudFront's Permissions-Policy is `microphone=()` everywhere today.
  `/accounts/practice/*` needs `microphone=(self)` (a separate response-headers
  policy on that path), or the browser will refuse the microphone.
- O-14: the private bucket and the daily `prune_practice_audio` job, only if
  recordings are to be kept.

Not built yet: the forced aligner (spec 47) our scorer needs, and links into
practice from the perek page.
