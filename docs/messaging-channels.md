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

## Telegram (D-40)

| Setting | Meaning |
| --- | --- |
| `TELEGRAM_ENABLED` | the reminders-page section, `/hooks/telegram/`, the daily message |
| `TELEGRAM_BOT_TOKEN` | from @BotFather (Parameter Store) |
| `TELEGRAM_WEBHOOK_SECRET` | the `secret_token` given to `setWebhook`; checked on every update |
| `TELEGRAM_BOT_NAME` | the bot's username, for the `t.me` link |
| `TELEGRAM_DAILY_CAP` | the most messages one run may send (default 5000) |

- Linking: "Connect Telegram" opens `t.me/<bot>?start=<token>`; the token is a
  short HMAC of the user id and the day (good for two days). The bot links the
  private chat that sends it; a chat belongs to one learner.
- Replies: done, stop, help (and `/stop`, `/help`). Group chats are ignored.
  Strangers are told how to connect and leave only a hash of the chat id.
- Scheduler: `manage.py send_daily_messages --channel telegram` every 15 minutes.
- One-time setup (Joey, once D-40 is yes): create the bot with @BotFather, then
  call `setWebhook` with `url=https://www.tanachstudy.com/hooks/telegram/`,
  `secret_token=<TELEGRAM_WEBHOOK_SECRET>` and `allowed_updates=["message"]`.
  CloudFront must forward `X-Telegram-Bot-Api-Secret-Token` on `/hooks/*`.
