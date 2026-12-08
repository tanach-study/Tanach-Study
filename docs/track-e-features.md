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
