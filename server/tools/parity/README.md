# Parity tools

Scripts for checking that the Django pages in `server/web/` match the old Gatsby
site (see `docs/gatsby-to-django-migration/phase-1-ui-port.md`). They are
development tools: they are not part of the Django app and need their own
packages (`requirements.txt`).

The live `app.tanachstudy.com` is a stale build, so the reference is a fresh
Gatsby build of the code in this repo against today's data.

The Gatsby code has since been deleted from `master`. `build_reference.sh` needs
it, so run that script from a checkout of commit `23ca4d5` (the last one that
has it). `compare.py` and `load_fixture.py` don't need Gatsby and work between
any two servers.

## Steps

1. **Build the reference site** (needs Node and network access; takes about a
   minute):

   ```
   server/tools/parity/build_reference.sh /tmp/parity
   python3 -m http.server 9000 --directory /tmp/parity/site/public
   ```

2. **Run Django with the same data.** From `server/`, with SQLite (`CI=true`):

   ```
   export CI=true SECRET_KEY=dev HOST=localhost DEBUG=1
   python manage.py migrate
   python tools/parity/load_fixture.py            # loads https://lachish.tanachstudy.com/all
   python manage.py runserver 8001
   ```

3. **Compare** (set up a venv with `pip install -r tools/parity/requirements.txt`;
   `shots` also needs Playwright's Chromium, or pass `--chromium PATH`):

   ```
   python tools/parity/compare.py inventory --public /tmp/parity/site/public --out /tmp/parity/pages.json
   python tools/parity/compare.py urls --inventory /tmp/parity/pages.json --base http://localhost:8001
   python tools/parity/compare.py dom  --inventory /tmp/parity/pages.json --reference http://localhost:9000 --base http://localhost:8001
   python tools/parity/compare.py shots /mishna-study/ /yerushalmi/ --reference http://localhost:9000 --base http://localhost:8001 --out /tmp/parity/shots
   ```

   `urls`, `dom`, `rendered` and `shots` take `--only /prefix/` to limit the pages and
   `--limit N` for an evenly spaced sample.

4. **Compare after the scripts have run, and after clicks.** The old site builds
   some of each page in the browser (part tabs, the Tanach and Mishna text), and
   the new pages have behavior of their own, so `dom` alone is not enough.
   `rendered` loads both sites in Chromium, waits for the page, and compares
   the resulting DOM; each `--step` is a Playwright selector that is clicked on
   both sites, with a comparison after every click:

   ```
   python tools/parity/compare.py rendered --inventory /tmp/parity/pages.json --only /tanach-study/ \
       --reference http://localhost:9000 --base http://localhost:8001 \
       --step 'div:text-is("Part B")' --step 'button:text-is("English")' --step 'button:text-is("Hebrew")'
   ```

   Only visible elements are clicked. Requests for the CDN's Tanach and Mishna
   text files are answered from `web/data/`, and other external requests are
   blocked, so runs are fast and repeatable. Add `--wait-for SELECTOR` if a page
   has no `#hebText`.

## What the DOM comparison ignores

- Gatsby's CSS-module class-name hashes, comments, whitespace, `id`, `style`,
  `tabindex` and `data-*` attributes, scripts and styles.
- The CDN prefix on URLs (the reference build has relative audio paths).
- A heading nested inside a heading (invalid HTML that the Gatsby site produces
  for Parasha Study's multi-line sponsors) is compared as an HTML parser reads
  it: an empty heading followed by the inner ones. The visible difference
  between the two is reproduced in CSS (`.sponsor-last`).
- Elements with the `hidden` attribute. The Django pages contain every variant
  of a selection (part, language, audio/video) and the scripts hide all but one;
  the reference only contains the selected one.
- Elements marked `data-parity-transparent`: wrappers that exist only for the
  scripts. Their children are compared as if the wrapper were not there.
- Intended differences, listed in `DEFAULT_IGNORE_SELECTORS` in `compare.py`
  (currently the Sefaria credit in the footer). Add more with `--ignore`.
- Class names that the Django CSS renamed because the Gatsby CSS modules gave
  several components classes with the same name (`CLASS_ALIASES` in
  `compare.py`), and teacher links, which the Django pages build with one
  slug function (the Gatsby links kept periods and internal spaces in some
  names).

Text that the old site loads in the browser (Tanach and Mishna text) is not in
its static HTML, so `dom` cannot see it; use `rendered`.
