# SMS and Telegram (spec 75) and the Release 12 tables (spec 73)

Everything here is **off** until its setting is on. Nothing is sent on Shabbat or
yom tov: the daily message skips rest days, and replies that arrive then are kept
and answered after havdalah (STOP takes effect at once, silently).

## Tables (migration 0091_release_12_practice)

- `LearnerSettings`: `sms_*` and `telegram_*` fields (number or chat id, opt-in
  time, on/off, time of day, last day sent).
- `ReadingAttempt`, `ChallengeLevel`, `Badge`, `PendingAudioDeletion` for reading
  practice (spec 74, later PRs). Deleting an account queues its practice audio
  keys so a prune job can remove them from the private bucket (O-14).

## SMS (D-37)

| Setting | Meaning |
| --- | --- |
| `SMS_ENABLED` | the reminders-page section, `/hooks/sms/`, the daily text |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | Twilio credentials (Parameter Store) |
| `SMS_FROM_NUMBER` | the 10DLC / toll-free sending number (O-10) |
| `SMS_WEBHOOK_URL` | the exact public URL Twilio signs |
| `SMS_DAILY_CAP` | the most texts one run may send (cost guard; default 200) |

- Linking: the learner enters a number, gets a 6-digit code (signed in the
  session; 5 tries, 10 minutes, 5 codes a day), and enters it.
- Replies: DONE marks today's perek, STOP ends texts, HELP answers with the
  carrier-required help text. Strangers leave only a salted hash of the number.
- Scheduler: `manage.py send_daily_messages --channel sms` every 15 minutes
  (`--dry-run` lists who is due).
- Infra: CloudFront must pass `/hooks/*` uncached with POST and the
  `X-Twilio-Signature` header; Twilio's inbound webhook points at `SMS_WEBHOOK_URL`.

The provider is behind `SmsSender`; tests use `FakeSmsSender`, so nothing reaches
Twilio from CI.
