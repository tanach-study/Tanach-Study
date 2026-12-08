# Track E: dedications, insights, Go deeper, the Shabbat reader and later ideas

Everything here ships **off**. Each part has its own setting (an environment
variable, default off) and names the decision that turns it on. Merging changes
nothing anyone sees.

## Dedications (spec 59, S8, S26) — `DEDICATIONS_ENABLED`, decision D-28

- **Sponsor a day, a perek or a sefer:** `/accounts/dedications/sponsor/`. The
  sponsor fills in the honoree (Hebrew name, honorific with the Sephardic forms
  נ״ע and ע״ה first), previews it and sends it. The request is saved as
  *pending* with a reference (`TS-DED-XXXXXX`). It shows only once staff
  **approve** it in the admin (Dedications, action "Approve the text").
- **Payment:** the site never takes a card. `tssite/content/payments.py` has a
  provider interface. `DEDICATION_PAYMENT_PROVIDER=fake` (default) takes no money
  and calls nothing; `donorbox` sends the sponsor to `DONORBOX_DEDICATION_URL`
  with the reference and price in the address. Prices: `DEDICATION_PRICES`
  (`day=180,perek=360,sefer=1800`), empty until D-28. Staff mark a payment
  received by hand (action "Mark the payment received").
- **Where lines show:** the perek page (the perek's, the sefer's, the site's day
  in New York, and a schedule's day when this perek is on that schedule that day)
  and each schedule card on Today. A Shabbat or yom tov has no learning, so its
  dedication shows on the learning day before and says so.
- **Learn לעילוי נשמת (the family split):** `/accounts/dedications/new/` creates a
  personal dedication of a sefer with one open share per perek. The public page
  `/d/<id>/` (the same for everyone, cached, `noindex`) shows the names as typed
  and the progress; family sign in at `/accounts/dedications/<id>/` and take
  perakim. A perek counts as done when its taker marks it learned after taking it.
  Personal dedications never show on the perek pages or Today.

## Insights for Jesse (spec 60, S17) — `STATS_BEACON_ENABLED` (D-36), `INSIGHTS_DASHBOARD_ENABLED`

- **Counting:** with `STATS_BEACON_ENABLED`, every page loads
  `web/static/web/js/stats-beacon.js`. When a recording starts, and when 90% has
  been heard, it posts the recording id to `POST /stats/play/` with
  `credentials: "omit"` (no cookies). The server adds one to
  `DailyStat(day, recording)` with an `F()` increment. No user, IP or cookie is
  stored. Repeats from one client within 30 s count once (a one-way hash of the
  address and browser kept in the cache for 30 s), bots are dropped by user agent,
  and more than 60 beacons a minute from one client get a 429. `day` is the New
  York date.
- **Dashboard:** `/admin/insights/` (staff only, never cached): plays, minutes,
  completions, perakim marked learned, active learners, a server-drawn SVG chart of
  plays a day, popular perakim (English and Hebrew) and teachers, followers of the
  shared schedules, own schedules by track, and reminder delivery by channel and
  status, over 7, 30, 90 or 365 days. `?format=csv` downloads it for sponsors.
- **Infra (Joey):** a CloudFront behaviour for `/stats/*` that allows POST,
  forwards the body and never caches (D-13). The cache is the default
  per-process memory cache, so the 30 s repeat check is per gunicorn worker;
  good enough for counts, and no new service is needed.
- **Privacy (C-12, with D-35):** the policy should say "We count how many times
  each recording is played, without recording who played it." The wording is for
  Jesse and Joey to add with the Privacy page; this PR does not change it.

## Quick insights and the teachers' anthology (spec 65, J27b, J27c) — `INSIGHTS_ANTHOLOGY_ENABLED` (D-10, D-30)

- `Insight` rows (admin: Insights) belong to a perek. With no verses an insight is
  one of the perek's **quick bullets** (structure or intertext, Gush style); with
  verses it is part of the **anthology**. Only *published* rows show.
- The perek page gets a **Go deeper** section: the bullets, then the anthology.
  `web/static/web/js/anthology.js` puts a small marker at the start of each pasuk
  that has insights and opens them in a side panel (a bottom sheet on a phone),
  closed by default. "Listen" plays the class from the insight's moment.
- **Our teachers first**, then Sephardic teachers, then the rest. Our own
  teachers' text shows in full. An **outside teacher** shows only as far as the
  row's `permission` allows: `none` hides it, `link` (the default) shows at most
  two sentences and the link, `excerpt` the excerpt and the link, `full` the
  whole text once permission is recorded. An outside insight with no link never
  shows.
- **From a class moment:** `/admin/tssite/insight/add/?recording=<id>&at_seconds=<s>&unit=<id>`
  opens the form filled in. When the transcript player (spec 48) lands, its
  staff view can link here.

## Other places in Tanach and Chazal's quotes (spec 66, J25b, J38f) — `PARALLELS_ENABLED` (D-24)

- The perek page's Go deeper section lists **other places in Tanach** for each
  pasuk, with the shared words marked in both verses. It reads only the committed
  file `tssite/library/data/parallels/<sefer>.json` and never calls Sefaria or
  Dicta. A starter file for Shofetim is included (668 places from our own text,
  plus three hand-entered parallels for perek 6: Shaul's answer in Shmuel I 9:21,
  Yirmiyahu's call in 1:6, Manoach's offering in 13:20). Review it before
  switching on.
- `manage.py generate_parallels [sefer ...] [--chapter N]` writes the files: runs of
  three or more words that this pasuk shares with at most four other places
  (from our own text), keeping any `curated` entries. `--fetch-sefaria` adds
  Sefaria's Tanakh links (needs `PARALLELS_FETCH_ENABLED`). `--chazal` adds "quoted
  N times in Chazal" per pasuk from Dicta's parallels service (needs
  `DICTA_PARALLELS_URL`, only once Dicta agree, D-24).
- `manage.py nakdan <file>` adds ניקוד to Hebrew we wrote with Dicta's Nakdan
  (needs `DICTA_NAKDAN_URL`, D-24) and writes `<file>.nikud.txt` to check by eye.
  The Dicta request formats are to be confirmed with Dicta.
- `ALHATORAH_LAB_URL` adds a link to AlHaTorah's Tanakh Lab once its address is
  checked.

## Structure overlays (spec 67; J34c, touches J30f/J27b) — Track E 05

- Flag: `STRUCTURE_OVERLAYS_ENABLED` (off). Gate: D-38 per the build brief; the spec
  ties the content sources (Har Etzion VBM, Herzog, Bar-Ilan) to D-30.
- Model `StructureOverlay` (migration 0083): perek, title, source name/URL, credit,
  `units` = list of `{start_verse, end_verse, label, letter?, pair_with?}`, status.
  Entered by hand in admin (C-15); the admin form refuses bad ranges and pairs.
- Letters: entered ones are kept; otherwise A, B, C… and a unit with `pair_with`
  gets its partner's letter with a prime (A B C B' A'). Pairs share a colour.
- Page: a "Structure:" bar above the text, **Off by default** (J26a). `structures.js`
  adds a coloured border per unit and a label (letter · title) on the outer side;
  "Off" removes everything, so the text is exactly as drawn. The credit shows while
  a structure is on. Without script, a plain list of the structures is shown.
- Nothing is fetched from outside; no structure is seeded (content needs D-30).

## The weekly Shabbat reader (spec 68; J35a, J35b, J36a; touches J37c, J38j) — Track E 06

- Flags: `SHABBAT_READER_ENABLED` (off; decision D-38), `READER_FETCH_ENABLED` (off:
  no feed is read), `READER_SEND_HOUR` (18), `READER_DEFAULT_TIMEZONE`
  (America/New_York, for subscribers without a time zone).
- Models (migration 0084): `ReaderSource` (tradition, language, site and feed,
  `permission` link | excerpt | full with a note recording any permission, topics,
  status), `ReaderWeek` (one per Shabbat, `approved_at/by`), `ReaderItem` (title,
  link, language, topics, excerpt, our synopsis, PDF only for `full`) in content;
  `ReaderSubscription` (writers, topics, language, enabled off, unsubscribe token,
  last sent) in reminders.
- Copyright (J35b): the email shows at most two sentences of a piece unless its
  source is `full`; the PDF link only for `full`.
- Staff: `seed_reader_sources` loads the starter ten (C-14, Sephardic first) as
  **unpublished**. `collect_reader_items` reads published sources' feeds into the
  week (only with `READER_FETCH_ENABLED`; RSS/Atom, DTDs refused); other pieces
  are entered in admin. Write or check every synopsis, then **Approve this week**
  (refused while a synopsis is missing). Pieces added after approval wait.
- Sending: `send_shabbat_reader` every 15 minutes (like `send_weekly_email`).
  Thursday 18:00 local; Wednesday when Thursday is a yom tov; never on Shabbat or
  yom tov; one per week; uses the reminders email sender (Django or SES).
  English pieces first, Hebrew in its own RTL section; Sephardic writers first.
- Learner: `/accounts/reader/` (writers, topics, language, on/off) and the one-click
  unsubscribe `/accounts/reader/unsubscribe/<token>/`; both 404 while the flag is off.
- AI-drafted synopses (spec): not built; staff write them. No outside calls.

## Later ideas (spec 80; S28, J27d, J11b, J19g) — Track E 07

Each part is off until its decision; together they keep the 'Later' ideas ready.

- **S28, Your year in Tanach** (`YEAR_IN_TANACH_ENABLED`): `/accounts/year/<hebrew year>/`
  (private, no-store) from Rosh Hashana to Erev Rosh Hashana: perakim learned (and
  times), minutes, days, best streak, books. `card.svg` is a 1080×1080 share card
  with numbers only, no name. `recap_ready_on(year)` = the day after Simchat Torah of
  the next year, moved past Shabbat/yom tov; no message sends it yet.
- **J27d, pasuk references** (`PASUK_REFERENCES_ENABLED`, `PASUK_REFERENCES_FETCH_ENABLED`):
  `PasukReference` (migration 0085), link only. `manage.py import_pasuk_references
  <sefer> <chapters…> --collection "Covenant and Conversation"` reads Sefaria's links
  API (only with the fetch setting) and loads drafts; publish in admin. Shown in Go
  deeper as "Discussed elsewhere".
- **J11b, linear gloss with the טעמים playback** (`LINEAR_FOLLOW_ENABLED`; D-14 and
  spec 50): `linear-follow.js` listens for `ts:word` events `{verse, word}` from the
  word-timing player (not in this code yet) and shows the word with its gloss from the
  page's linear English. Loaded only when linear English exists for the perek.
- **J19g, Ask over outside teachers** (`ASK_OUTSIDE_TEACHERS`, empty; D-10): Ask
  (spec 52) is not in this code, so this is the interface it will call
  (`outside_passages(query, index)`), filtering to teachers with recorded permission.
