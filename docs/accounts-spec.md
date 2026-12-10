# Accounts spec: Sign in with Google

Status: v1 built in #225 (app) and #226 (CloudFront); placeholder pages in #224.
How it works today is in [architecture.md](architecture.md#accounts); this file
is what v1 is, why, and what is left.

## Goal

Visitors can sign in and see an account page. v1 is the foundation for per-user
features (own schedules, notification settings), which come later.

## v1 requirements

| | |
|---|---|
| Provider | Google only (OIDC, scopes `openid email profile`) |
| Library | django-allauth, Google provider; no `django.contrib.sites` |
| Credentials | None locally: no passwords, no sign-up form. `/admin/` keeps its password login |
| Identity | One account per Google user, matched on Google's `sub`, never on email |
| Email conflicts | Emails need not be unique; accounts are never merged by email |
| Stored | Name, email, picture URL. No Google tokens |
| Pages | `/accounts/login/`, `/accounts/today/` (where sign-in lands; see architecture.md), `/accounts/profile/` (name, email, picture, sign out), `/privacy/`, `/terms/` |
| Menu | One "Sign In" link, the same for every visitor |
| Host | Served only on `ACCOUNTS_HOST` (`www.tanachstudy.com`); other hosts redirect there |
| Off switch | No `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`: every `/accounts/` URL is a 404 and there is no menu link |

## Invariants

1. Every `/accounts/` response is `no-store, private` and `noindex`.
2. Public pages are identical for every visitor: no `Set-Cookie`, no
   `Vary: Cookie`, and no public template reads `request.user`.
3. CloudFront never caches `/accounts` or `/accounts/*`.
4. The enforced CSP `form-action` allows `https://accounts.google.com` (Chrome
   checks it against the redirect after the sign-in form post).
5. Secrets live in Parameter Store, never in the repo or image.

Tests for 1, 2 and 4 are in `web/test_accounts.py`.

## Decisions

- **allauth over Cognito.** Both cost $0 at this scale (Cognito's free tier is
  10,000 monthly active users). Cognito adds Terraform and a vendor hop in the
  login path without removing the hard part (Apple's developer setup), and the
  identities would live outside our Postgres.
- **Google only.** Apple needs a paid developer account, a Services ID, a signing
  key, and a client-secret JWT regenerated at most every six months.
- **Social-only.** Local passwords would need email verification, password reset
  (so a mail sender) and account-enumeration defenses. Staff already have `/admin/`.
- **One host, `/accounts/` on `www.`.** A separate `login.` host buys little for
  one app and one origin: it would need a cross-host session or a shared cookie,
  which removes the isolation it is for.
- **No merge by email.** An unverified address could otherwise be used to take
  over an account. Allauth's duplicate-email handling would also send a user
  whose email matches a staff account to a signup form, so unique email is off.
- **Settings, not the sites framework.** The Google app comes from environment
  variables like the rest of the configuration; no database row to forget.

## Rollout

1. Merge #224, #225 and #226 in any order (all are safe with sign-in off).
2. Replace the "Coming soon" text in `/privacy/` and `/terms/` with real text.
3. Google Cloud: consent screen (External, published to production) linking those
   pages, and a Web OAuth client with redirect URI
   `https://www.tanachstudy.com/accounts/google/login/callback/`.
4. Parameter Store (`/tanach-study/prod/`): `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, `ACCOUNTS_HOST=www.tanachstudy.com`.
5. Run **Terraform** (`plan`, then `apply`) for #226, then **Deploy**.
6. Check on `www.`: sign in, account page, sign out; `curl -I` on
   `/accounts/login/` shows `no-store` and a CloudFront `Miss`.

## Since v1

- **Account deletion** (`/accounts/delete/`, linked from the account page)
  arrived with the first per-learner data. It deletes the user and, by
  `CASCADE`, their progress, learning days, settings and own schedules.
- **`Schedule.owner`**: a nullable FK, so existing public schedules and feed URLs
  keep working; a learner's own schedules have an owner.

## Not in v1

| Item | Notes |
|---|---|
| Apple sign-in | Add the allauth provider once there is a developer account; Apple also requires in-app account deletion |
| Notifications | Needs a mail sender (SES), a scheduled job, unsubscribe links |
| Unique emails | Decide before sending any email: today two accounts can share one |
| Session cleanup | Run `clearsessions` periodically; no job runner exists yet |
