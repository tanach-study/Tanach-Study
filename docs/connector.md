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
