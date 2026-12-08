# The app (iOS and Android) and push reminders (spec 70)

**Status: ready to build, not published.** Decision **D-19** (native app now or PWA
first; Apple Developer $99/yr and Google Play $25 accounts in Tanach Study's name,
O-11) comes first. Nothing here creates an account, a Firebase project or a store
listing.

## What the app is

`mobile/` is a [Capacitor](https://capacitorjs.com) 8 project. The app opens
`https://www.tanachstudy.com/accounts/today/?source=app` in its web view
(`capacitor.config.json` `server.url`), so every page is the live site and a site
deploy updates the app. The native shell adds what Apple's guideline 4.2 asks of a
wrapper: push notifications, background audio with lock-screen controls, and
offline downloads.

The site's scripts see `window.Capacitor` inside the app: `web/static/web/js/push.js`
uses the native push plugin there, and Web Push in a browser.

Note: Capacitor describes `server.url` as meant for live reload. If Apple objects, bundle
a small start page in `www/` that loads the site (the same code works).

## Build (on a Mac with Xcode, and Android Studio)

```bash
cd mobile
npm install
npx cap add ios && npx cap add android     # generates mobile/ios and mobile/android
npx cap sync
```

Then, once:

- **iOS** (`npx cap open ios`): Signing & Capabilities → add *Push Notifications* and
  *Background Modes → Audio, AirPlay, and Picture in Picture*. Put
  `GoogleService-Info.plist` from the Firebase project in `App/App`.
- **Android** (`npx cap open android`): put `google-services.json` in `android/app`.
- Icons and splash: `npx @capacitor/assets generate` from `web/static/web/brand/`.

A debug build on a phone should: open Today signed in (Google sign-in opens in the web
view; allowNavigation lists accounts.google.com), play a perek with the screen locked,
and receive a test push (below). These are manual checks; none were run from here.

## Push reminders

Behind **`PUSH_ENABLED`** (off). With it on, the reminders page
(`/accounts/reminders/`) gets "Notifications on this device".

| Piece | Where |
|---|---|
| Register a device (idempotent, private) | `POST /accounts/devices/` `{"platform": "ios"\|"android"\|"web", "token": …}`; `POST /accounts/devices/remove/` |
| What a browser shows | `GET /accounts/push/latest/` (Web Push carries no payload) |
| Senders | `tssite/reminders/push.py`: `PushSender` protocol, `FakePushSender`, `FcmSender` (FCM HTTP v1, iOS through FCM's APNs link), `WebPushSender` (VAPID) |
| Daily run | `manage.py send_daily_push` every 15 minutes, next to `send_daily_reminders` |

Rules are the daily email's: the learner's reminder time and time zone (earlier before
Shabbat and yom tov), one a day per device, **nothing on Shabbat, yom tov, a pause or
before the start**. A dead token switches the device off.

Settings (Parameter Store, `/tanach-study/prod/`):

- `PUSH_ENABLED=1`
- `FCM_SERVICE_ACCOUNT_JSON`: the Firebase service account key (JSON) with the
  *Firebase Cloud Messaging API* role. Upload the APNs auth key (.p8) to the Firebase
  project for iPhones.
- `WEB_PUSH_VAPID_PRIVATE_KEY`: a P-256 key in PEM
  (`openssl ecparam -name prime256v1 -genkey -noout -out vapid.pem`); newlines may be
  written as `\n`. `WEB_PUSH_SUBJECT` defaults to `mailto:info@tanachstudy.com`.
- `PUSH_DAILY_CAP` (default 5000).

Infra for Joey: the scheduler entry for `send_daily_push`; `/accounts/*` is already
never cached.

## Offline downloads

Behind **`OFFLINE_DOWNLOADS_ENABLED`** (off). With it on, every page loads
`web/static/web/js/offline.js`, which puts a "Download" button under each class
(`<audio data-recording-id>`), and `/downloads/` lists what is on the device.

- **In the app:** the MP3 is saved with the Capacitor Filesystem plugin
  (`downloadFile`, no CORS needed) and played from the phone.
- **In a browser:** the MP3 is fetched with CORS and kept in Cache Storage (`ts-audio`)
  under `/offline-audio/<id>`; the service worker answers that address, Range
  requests included (206), so the player can seek in airplane mode. The store survives
  new worker versions.
- The list of downloads lives on the device (localStorage), never on our server.

**Infra for Joey (O-13):** browsers can only download if `cdn.tanachstudy.com` sends
CORS headers for the site: on the S3 bucket (or a CloudFront response-headers policy)
allow `GET`/`HEAD` from `https://www.tanachstudy.com` (and `https://tanachstudy.com`),
expose `Content-Length`, `Content-Range`, `Accept-Ranges`, and have CloudFront forward
the `Origin` header (or use the CORS-S3Origin origin request policy). Until then the
button says "Download not available yet" in a browser; the app works without it.
The report-only CSP already lists the CDN in `connect-src`.

Manual checks (not run from here): download a perek, switch to airplane mode, play and
seek it, on iPhone Safari, Android Chrome and both app builds.
