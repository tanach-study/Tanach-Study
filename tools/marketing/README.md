# Marketing page tools

The marketing pages (home, About, Donate, the program landing pages and so on)
were lifted from the Squarespace site. They are ordinary Django templates plus
`web/data/marketing/pages.json`, served by `web/views/marketing.py`. These tools
regenerate them from Squarespace and check the result against it. You only need
them to refresh the pages or to verify a layout change; they are not part of the
Docker image.

## Layout

| File | What |
|---|---|
| `build_pages.py` | Fetches each page of the Squarespace sitemap and writes the templates, the shared header and footer, `pages.json` and the vendored stylesheets |
| `render_blocks.cjs` | Used by `build_pages.py`: renders the components Squarespace builds in the browser (forms, blog lists, event lists) |
| `asset-manifest.json` | Squarespace image URL to its path on the CDN (`assets/marketing/...`) |
| `capture.cjs` | Screenshots pages at 1440, 768 and 390 px wide |
| `diff.cjs` | Compares two directories of screenshots and prints the share of differing pixels |

## Refreshing the pages

Needs network access to `www.tanachstudy.com` and Squarespace's CDNs, Node with
Playwright installed globally, and the dev dependencies (`uv sync --dev`).

```
SSL_CERT_FILE=<ca bundle if needed> uv run python tools/marketing/build_pages.py
```

`--only /about /donate` rebuilds a few pages. The output is committed. Images
are not: they live on the CDN (`cdn.tanachstudy.com/assets/marketing/`). A page
that uses an image missing from `asset-manifest.json` is reported at the end of
the run; download it, upload it to the CDN and add it to the manifest.

## Comparing with Squarespace

```
cd tools/marketing && npm install
export NODE_PATH=$(npm root -g)

# The frozen reference, from the live Squarespace site (its paths have no slash)
node capture.cjs https://www.tanachstudy.com /tmp/ref /about /donate

# The Django site, running locally
node capture.cjs http://localhost:8000 /tmp/act /about/ /donate/

node diff.cjs /tmp/ref /tmp/act --out /tmp/diff
```

`WIDTHS=desktop` captures one width (run one process per width to go faster).
`LOCAL_ASSETS=<dir>` answers CDN image requests from `<dir>/assets/marketing/`
for images not uploaded yet.

## What to expect

- Headings use Jost in place of Adobe's Futura PT, so heading text never matches
  to the pixel.
- Videos are Squarespace's click-to-play thumbnails; `marketing.js` swaps in the
  YouTube player (through `cdn.embedly.com`) when one is clicked. The About page's
  video renders blank in a headless Squarespace capture but plays here.
- Squarespace's own scripts are not loaded. `web/static/web/marketing/js/marketing.js`
  covers the mobile menu, the header height, the contact form and the dead forms.
