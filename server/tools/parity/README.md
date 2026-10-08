# Parity tools

Scripts for checking that the Django pages in `server/web/` match the old Gatsby
site (see `docs/gatsby-to-django-migration/phase-1-ui-port.md`). They are
development tools: they are not part of the Django app and need their own
packages (`requirements.txt`).

The live `app.tanachstudy.com` is a stale build, so the reference is a fresh
Gatsby build of the code in this repo against today's data.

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

   `urls`, `dom` and `shots` take `--only /prefix/` to limit the pages and
   `--limit N` for an evenly spaced sample.

## What the DOM comparison ignores

- Gatsby's CSS-module class-name hashes, comments, whitespace, `id`, `style`,
  `tabindex` and `data-*` attributes, scripts and styles.
- The CDN prefix on URLs (the reference build has relative audio paths).
- Elements with the `hidden` attribute. The Django pages contain every variant
  of a selection (part, language, audio/video) and the scripts hide all but one;
  the reference only contains the selected one.
- Elements marked `data-parity-transparent`: wrappers that exist only for the
  scripts. Their children are compared as if the wrapper were not there.
- Intended differences, listed in `DEFAULT_IGNORE_SELECTORS` in `compare.py`
  (currently the Sefaria credit in the footer). Add more with `--ignore`.

Text that the old site loads in the browser (Tanach and Mishna text) is not in
its static HTML, so the DOM comparison cannot see it.
