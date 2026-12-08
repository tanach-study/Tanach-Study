# The Alexa skill (spec 78, S21)

"Alexa, ask Tanach Study to play today's perek." The skill is hosted in Django at
`POST /hooks/alexa/` (`web/views/voice.py`, `tssite/reminders/alexa.py`), on when
`ALEXA_ENABLED=1` and `ALEXA_SKILL_ID` is the skill's id. Decision **D-19**.

- Every request is verified as Amazon requires for skills outside Lambda: the
  certificate URL, the chain (to Mozilla's roots, valid now, for
  echo-api.amazon.com), the `Signature-256` over the body, and a timestamp within
  150 seconds. The skill id must match.
- It plays the public שניים ליום (`VOICE_PUBLIC_SCHEDULE`) in New York time with
  the AudioPlayer interface, queueing the day's next perek as one ends. On
  Shabbat and yom tov it says so and offers a review: the last learning day's
  perek. Pause, Resume, Help and Stop work. Names are spoken with the site's
  Sephardic transliteration ("Yehoshua, perek 3").
- Not built: account linking for a personal Today (needs spec 76's OAuth
  provider), and Google Assistant (Conversational Actions were retired; Android
  users get the app's media session, which Assistant can control).

## Setting it up (Joey, after D-19)

1. In the Alexa developer console create a Custom skill with the AudioPlayer
   interface, endpoint HTTPS `https://www.tanachstudy.com/hooks/alexa/`
   ("my endpoint has a certificate from a trusted authority"), and paste
   `interaction-model.en-US.json`.
2. Put the skill id in Parameter Store as `ALEXA_SKILL_ID`; set `ALEXA_ENABLED=1`.
3. CloudFront: forward `Signature-256` and `SignatureCertChainUrl` on `/hooks/*`.
4. The app must be able to reach `https://s3.amazonaws.com/echo.api/` to fetch
   Amazon's certificate (outbound HTTPS from the EC2 host).
5. Test in the console's Test tab and save the transcript for the PR.
