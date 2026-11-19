---
name: validate-changes
description: Validate any change to this repo by running Django locally, exercising the change in a real browser, and putting screenshots of it working in the PR description. Use for every change, before opening or updating a PR.
---

# Validate a change

Passing lint and tests is not validation. Run the app and look at it.

1. **Run Django locally.**
   ```
   uv sync --all-extras --dev
   CI=true SECRET_KEY=dev DEBUG=1 HOST=localhost uv run python manage.py migrate
   CI=true SECRET_KEY=dev DEBUG=1 HOST=localhost uv run python manage.py runserver
   ```
   `CI=true` uses SQLite, so pages that read the database need data (see the
   README). If `psycopg2` will not build, add `--no-install-package psycopg2` to
   `uv sync`.
2. **Exercise the change in a browser.** Playwright is preinstalled in cloud
   sessions. Load every page the change touches at 1440 and 390 px wide, click
   through the new behaviour, and watch for console errors and failed requests.
   For changes with no page (settings, middleware, feeds), do the equivalent with
   `curl` and keep the output.
3. **Screenshot it working.** Full page, one per page or state you changed, and a
   before and after for changes to an existing page.
4. **Put the screenshots in the PR description.**
   - On a local computer (not a cloud session), try uploading the images
     directly with `gh` and embed the URLs it gives you.
   - In a cloud session, or if `gh` cannot upload them, publish them as an
     artifact, one per PR: a page with each screenshot and a caption saying what
     it shows, made with `publish_files` (an `index.html` plus the images, read
     from the session scratchpad). Link it from the description. An artifact is
     visible only to its author until they share it, so say that in the
     description.
5. **Say what you could not test** (a host the sandbox blocks, data you did not
   have) instead of leaving an unchecked box.

Then run the checks in `AGENTS.md` ("Before you push").
