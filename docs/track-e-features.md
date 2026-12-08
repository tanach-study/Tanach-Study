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
