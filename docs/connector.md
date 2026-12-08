# The Tanach Study connector (spec 53)

An MCP (Model Context Protocol) server at `https://www.tanachstudy.com/mcp`, so
ChatGPT, Claude and other AI tools can search our classes and get today's
learning. Read-only, no sign-in, nothing personal.

**Off by default:** `CONNECTOR_ENABLED` (D-23). While off, `/mcp` and
`/connector/` are 404s.

## Protocol

Streamable HTTP, stateless (`web/views/mcp.py`, `tssite/connector/server.py`):

- `POST /mcp` with one JSON-RPC 2.0 message; the answer is one JSON body. A
  notification gets `202` and no body. `GET` is `405` (no event stream).
- Methods: `initialize` (protocol versions 2025-06-18, 2025-03-26, 2024-11-05),
  `ping`, `tools/list`, `tools/call`. Tool failures come back as a result with
  `isError: true`; bad arguments as JSON-RPC error `-32602`.
- No SDK: the few methods are implemented with pydantic models, so it runs in
  the gunicorn sync workers as is.
- `Cache-Control: no-store`. An `Origin` header, if present, must be ours or in
  `CONNECTOR_ALLOWED_ORIGINS`. `CONNECTOR_RATE_LIMIT_PER_HOUR` (600) per visitor.
- Logged: the tool's name and how long it took. Nothing else.

## Tools (`tssite/connector/tools.py`)

| Tool | Input | Returns |
|---|---|---|
| `search_recordings` | `query`, `sefer`, `perek`, `teacher` (any) | classes, with what the teacher said and the minute when the match is in a reviewed transcript |
| `get_perek` | `sefer`, `perek` | the perek's classes, published summaries (Har Etzion's as an excerpt, D-7), text links |
| `todays_learning` | `schedule` (`shnayim`, `parasha`, `mishna`, `daf`), `date`, `calendar` | the day's items, or the rest state and reason on שבת and חג |
| `find_pasuk` | `phrase`, `sefer` | pesukim containing the Hebrew words |
| `get_transcript_excerpt` | `recording_id`, `around_ms` | up to about a minute of what the teacher said (reviewed transcripts only) |

Every item has `credit` (`teacher`, `publisher: "Tanach Study"`) and a
tanachstudy.com `url`; Sephardic teachers are listed first; Hebrew and English
names are both given, as plain text.

## Trying it

```bash
curl -s https://www.tanachstudy.com/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"todays_learning","arguments":{"schedule":"daf"}}}'
```

Or the official MCP Inspector (`npx @modelcontextprotocol/inspector`), transport
"Streamable HTTP", URL `http://localhost:8000/mcp` with `CONNECTOR_ENABLED=1`.

## Adding it to ChatGPT and Claude

Both let a user add a *custom connector* by its URL (the menus move; check each
product's help). Listing in their directories is spec 54
(`docs/connector-listing.md`) and needs Jesse's written OK (D-23).

## Personal tools (spec 76)

**Off by default:** `CONNECTOR_OAUTH_ENABLED` (D-23, "allow sign-in from AI
tools"). While off, every endpoint below is a 404 and Bearer tokens are ignored.

A learner connects their account with OAuth 2.1 and gets tools that act only for
them. The authorization server is django-oauth-toolkit (DOT 3.4, the library
spec 73 names); `tssite/connector/oauth.py` is the typed layer over it.

| URL | What |
|---|---|
| `/.well-known/oauth-authorization-server` | RFC 8414 metadata (S256 only, code + refresh grants) |
| `/.well-known/oauth-protected-resource[/mcp/me]` | RFC 9728: which server issues tokens for the connector |
| `POST /o/register/` | RFC 7591 dynamic client registration: open (ChatGPT and Claude register themselves), narrowed to the code flow and https redirect URIs, `CONNECTOR_REGISTER_PER_HOUR` per visitor |
| `/accounts/oauth/authorize/` | the consent screen (`web/templates/oauth2_provider/authorize.html`); under /accounts/ for the sign-in session and no-store |
| `POST /o/token/`, `POST /o/revoke_token/` | tokens; refresh tokens rotate, reuse revokes the family |
| `/mcp/me` | the connector with a token required: no token → 401 with `WWW-Authenticate: Bearer resource_metadata=…`, which starts the client's OAuth |
| `/accounts/connections/` | the learner's connected apps, with Disconnect |

`/mcp` also accepts a token (a bad one is a 401), so one connector URL can serve
both; `/mcp/me` exists because clients only start OAuth when the server asks.

Scopes (`CONNECTOR_SCOPES`): `read:progress` (default) → `my_today`,
`my_progress`, `my_resume_point`; `write:progress` → `mark_done`;
`write:reminders` → `set_reminder` (email only; it needs a Google-verified
address, 05:00–22:00, and never sends on שבת or יום טוב).

Security: PKCE S256 required, codes live 60 seconds, access tokens an hour,
refresh tokens 90 days, tokens stored only as SHA-256 checksums, exact redirect
URI match, RFC 9207 `iss` on the redirect, registration tokens belong to no
learner and open no tools, a deactivated account's tokens stop at once.

Try it with the MCP Inspector against a dev server (`DEBUG=1` allows
`http://localhost` redirect URIs): URL `http://localhost:8000/mcp/me`, then
"Open Auth Settings" → "Quick OAuth Flow".
