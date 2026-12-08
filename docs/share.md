# Share cards (spec 57, S7)

**Off by default:** `SHARE_CARDS` (D-17: the cards use the שמות הקודש print rule).

- `/p/<sefer>/<perek>/<pasuk>/` — share landing (db_page, cached, the same for
  everyone): Open Graph tags (`og:title` "Judges 6:12 · שופטים ו׳:י״ב", the
  pasuk as `og:description`, `og:image` = `web/static/web/brand/share-card.png`
  1200×630), the card, the text, "Open the perek". With script people are sent
  on to `/tanach-study/perakim/<sefer>/<perek>/#v<pasuk>` (crawlers don't run
  script). Torah pesukim go to the sefer's parasha page.
- `/p/<sefer>/<perek>/<pasuk>.svg` — the card, 1200×630 SVG with the ת mark,
  Hebrew (right-aligned, shaped by the viewer) and English. SVG because there is
  no image library to shape Hebrew into a PNG (spec 57's fallback). Its own CSP
  `default-src 'none'`.
- The Names: `print_safe` (ה׳) and `print_safe_english` (L-RD) on every card,
  landing and description — cards get forwarded and printed.
- Perek page (only while on): tap a pasuk's number to share it; "Share from
  12:20" under each recording shares `?t=<seconds>&r=<recording>` (player.js
  cues that point). `#v11` highlights the pasuk. Web Share API on phones, copy
  link elsewhere (`web/static/web/js/share.js`).
- The OG image's source is `docs/share-card-source.html` (rendered with
  headless Chrome).

Manual checks before turning it on: paste a /p/ link into WhatsApp and the
Facebook Sharing Debugger (title, pasuk, image), and look at a few cards with
long pesukim.
