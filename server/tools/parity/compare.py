"""Compare the Django pages with the old Gatsby site.

The reference is a Gatsby build of the current code and data (see
build_reference.sh), served over HTTP. The Django side is a local server loaded
with the same data (see load_fixture.py). Subcommands:

  inventory  list every page the reference build contains
  urls       check that every page of the inventory exists on the Django side
  dom        compare the HTML structure and text of the pages
  shots      compare full-page screenshots

Typical run, from server/:

  python tools/parity/compare.py inventory --public /path/to/site/public --out inv.json
  python tools/parity/compare.py urls --inventory inv.json --base http://localhost:8001
  python tools/parity/compare.py dom --inventory inv.json \\
      --reference http://localhost:9000 --base http://localhost:8001

Needs the packages in requirements.txt (beautifulsoup4, lxml; pillow and
playwright for `shots`).
"""

import argparse
import difflib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Differences that are intended, as CSS selectors removed from both sides
DEFAULT_IGNORE_SELECTORS = [".sefaria-credit"]
# Attributes that never take part in the comparison
# ("selected" is how an <option> is marked in HTML; React sets the selection as a
# property after it builds a page in the browser, so the attribute comes and goes
# without any visible difference)
# ("preload" is set to "none" on the Django pages' audio elements that are not
# shown, so the browser does not fetch every recording of a perek)
IGNORED_ATTRIBUTES = {"id", "tabindex", "style", "hidden", "selected", "preload"}
CDN = "https://cdn.tanachstudy.com"


def fetch(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "parity-tools"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, ""
    except urllib.error.URLError as error:
        return 0, str(error)


def cmd_inventory(args):
    public = Path(args.public)
    paths = []
    for index in sorted(public.rglob("index.html")):
        relative = index.parent.relative_to(public).as_posix()
        path = "/" if relative == "." else f"/{relative}/"
        # Not compared: Gatsby's own pages, and "/", which only redirects to
        # www.tanachstudy.com (handled at cutover, not by the ported pages)
        if path in ("/", "/404/", "/offline-plugin-app-shell-fallback/"):
            continue
        paths.append(path)
    Path(args.out).write_text(json.dumps(paths, indent=1), encoding="utf-8")
    print(f"{len(paths)} pages written to {args.out}")


def load_paths(args):
    if not args.inventory:
        sys.exit("--inventory is required (or list the paths on the command line)")
    paths = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
    if args.only:
        paths = [p for p in paths if p.startswith(args.only)]
    if args.limit:
        step = max(1, len(paths) // args.limit)
        paths = paths[::step][: args.limit]
    return paths


def cmd_urls(args):
    paths = load_paths(args)

    def check(path):
        status, _ = fetch(args.base + path)
        return path, status

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(check, paths))
    bad = [(p, s) for p, s in results if s != 200]
    print(f"{len(results) - len(bad)} of {len(results)} pages returned 200")
    for path, status in bad[: args.show]:
        print(f"  {status}  {path}")
    if len(bad) > args.show:
        print(f"  ... and {len(bad) - args.show} more")
    return 1 if bad else 0


# Classes that were renamed in the Django CSS because the Gatsby CSS modules
# gave several components classes with the same name; mapped back to the
# original name for the comparison
CLASS_ALIASES = {
    "audio-tabs-container": "tabs-container",
    "video-tabs-container": "tabs-container",
    "teamim-tabs-container": "tabs-container",
    "teamim-active-reader": "active-reader",
    "nach-active-part": "active-part",
    "tanach-active-part": "active-part",
    "mp-tab-li": "tab-li",
    "mp-active-tab": "active-tab",
    "mp-tab-content": "tab-content",
    "is-active": "active",
}
# Classes that exist only in the Django markup, to reproduce the look of the
# old pages, and play no part in the comparison
IGNORED_CLASSES = {"sponsor-last"}
# ...and a class the old markup has by accident: the inactive Audio/Video tab
# of the Mishna player gets the word "false" (a JavaScript expression that was
# printed into the class list)
IGNORED_CLASSES |= {"false"}


def normalize_class(name):
    """Strip the hash Gatsby adds to CSS module class names."""
    match = re.match(r"^[A-Za-z]+-module--(.+)--[0-9a-f]{5}$", name)
    name = match.group(1) if match else name
    return CLASS_ALIASES.get(name, name)


def normalize_url(value):
    if value.startswith(CDN):
        value = value[len(CDN) :]
    if value.startswith("/teachers/"):
        # The Django pages use one teacher-slug function; Gatsby's links kept
        # periods and internal spaces in some names. Compare on the common form.
        value = value.replace(".", "").replace("%20", "-").replace(" ", "-")
    return value


def dump_dom(html, ignore_selectors):
    """Reduce a page to a list of lines describing its visible structure."""
    from bs4 import BeautifulSoup, Comment

    soup = BeautifulSoup(html, "lxml")
    body = soup.body
    if body is None:
        return ["<no body>"]
    for selector in ignore_selectors:
        for element in body.select(selector):
            element.decompose()
    # A heading inside a heading is not valid HTML: an HTML parser reads it as
    # an empty heading followed by the inner ones, but React builds it nested in
    # the browser. Compare both the way the parser reads it.
    for outer in body.find_all(re.compile(r"^h[1-6]$")):
        anchor = outer
        for inner in outer.find_all(re.compile(r"^h[1-6]$"), recursive=False):
            inner.extract()
            anchor.insert_after(inner)
            anchor = inner
    # Variants that the page scripts show and hide are present in the Django
    # HTML; the reference only contains the selected one
    for element in body.select("[hidden], script, style, noscript"):
        element.decompose()
    wrapper = body.find(id="gatsby-focus-wrapper")
    root = wrapper or body

    lines = []

    def walk(node, depth):
        pending = []

        def flush():
            text = re.sub(r"\s+", " ", "".join(pending)).strip()
            if text:
                lines.append("  " * depth + f'"{text}"')
            pending.clear()

        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, str):
                pending.append(child)
                continue
            if child.has_attr("data-parity-transparent"):
                # A wrapper that exists only for the scripts; compare its content
                flush()
                walk(child, depth)
                continue
            flush()
            classes = sorted(
                normalize_class(c)
                for c in child.get("class", [])
                if c not in IGNORED_CLASSES
            )
            attrs = [
                f"{key}={normalize_url(' '.join(value) if isinstance(value, list) else value)}"
                for key, value in sorted(child.attrs.items())
                if key != "class"
                and key not in IGNORED_ATTRIBUTES
                and not key.startswith("data-")
            ]
            label = child.name
            if classes:
                label += " ." + ".".join(classes)
            if attrs:
                label += " " + " ".join(attrs)
            lines.append("  " * depth + f"<{label}>")
            walk(child, depth + 1)
        flush()

    walk(root, 0)
    return lines


def cmd_dom(args):
    paths = load_paths(args)
    ignore = DEFAULT_IGNORE_SELECTORS + (args.ignore or [])

    def compare(path):
        ref_status, ref_html = fetch(args.reference + path)
        new_status, new_html = fetch(args.base + path)
        if ref_status != 200 or new_status != 200:
            return path, [f"status: reference={ref_status} django={new_status}"]
        a = dump_dom(ref_html, ignore)
        b = dump_dom(new_html, ignore)
        if a == b:
            return path, []
        return path, list(
            difflib.unified_diff(a, b, "reference", "django", lineterm="", n=1)
        )

    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(compare, paths))
    different = [(p, d) for p, d in results if d]
    print(f"{len(results) - len(different)} of {len(results)} pages match")
    for path, diff in different[: args.show]:
        print(f"\n== {path} ({len(diff)} diff lines)")
        print("\n".join(diff[: args.lines]))
    if len(different) > args.show:
        print(f"\n... and {len(different) - args.show} more differing pages:")
        for path, _ in different[args.show : args.show + 10]:
            print(f"  {path}")
    return 1 if different else 0


def cmd_rendered(args):
    """Compare the pages after their scripts have run, optionally after clicks.

    The old site builds part tabs and loads the Tanach and Mishna text in the
    browser, so its static HTML is incomplete. This loads both sites in
    Chromium, waits for the text, and compares the resulting DOM; with --step
    it also clicks through the page on both sites and compares after each
    click. Requests to the CDN's text files are answered from web/data/, and
    other external requests are blocked, to keep this fast and repeatable.
    """
    import asyncio

    from playwright.async_api import async_playwright

    paths = args.paths or load_paths(args)
    ignore = DEFAULT_IGNORE_SELECTORS + (args.ignore or [])
    data_dir = Path(__file__).resolve().parents[2] / "web" / "data"
    text_url = re.compile(
        r"^https://cdn\.tanachstudy\.com/assets/(tanach|mishna)/([\w.-]+\.json)$"
    )
    allowed_hosts = {
        urllib.parse.urlparse(u).netloc for u in (args.reference, args.base)
    }

    async def route(route):
        url = route.request.url
        match = text_url.match(url)
        if match and (data_dir / match.group(1) / match.group(2)).exists():
            await route.fulfill(
                path=str(data_dir / match.group(1) / match.group(2)),
                content_type="application/json",
                headers={"access-control-allow-origin": "*"},
            )
        elif urllib.parse.urlparse(url).netloc in allowed_hosts:
            await route.continue_()
        else:
            await route.abort()

    async def snapshot(page):
        return dump_dom(await page.content(), ignore)

    async def states(browser, base, path):
        """The DOM after loading the page and after each step."""
        context = await browser.new_context(viewport={"width": 1280, "height": 900})
        page = await context.new_page()
        await page.route("**/*", route)
        result = []
        try:
            await page.goto(base + path, wait_until="domcontentloaded", timeout=60000)
            if args.wait_for:
                await page.wait_for_selector(
                    args.wait_for, timeout=60000, state="attached"
                )
            await page.wait_for_timeout(args.settle_ms)
            result.append(("load", await snapshot(page)))
            for step in args.step or []:
                # Only visible elements: the Django pages also contain the
                # hidden variants (the other parts' tabs, for example)
                target = page.locator(f"{step} >> visible=true")
                if await target.count() == 0:
                    result.append((step, ["no such element"]))
                    continue
                await target.first.click(timeout=5000)
                await page.wait_for_timeout(args.settle_ms)
                result.append((step, await snapshot(page)))
        except Exception as error:
            result.append(
                ("load", [f"error: {type(error).__name__}: {str(error)[:100]}"])
            )
        finally:
            await context.close()
        return result

    async def run():
        semaphore = asyncio.Semaphore(args.workers)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                executable_path=args.chromium or None
            )

            async def compare_page(path):
                async with semaphore:
                    ref, new = await asyncio.gather(
                        states(browser, args.reference, path),
                        states(browser, args.base, path),
                    )
                diffs = []
                for (name, a), (_, b) in zip(ref, new, strict=False):
                    if a != b:
                        diffs.append(
                            (
                                name,
                                list(
                                    difflib.unified_diff(
                                        a, b, "reference", "django", lineterm="", n=1
                                    )
                                ),
                            )
                        )
                return path, diffs

            results = await asyncio.gather(*(compare_page(p) for p in paths))
            await browser.close()
            return results

    results = asyncio.run(run())
    different = [(p, d) for p, d in results if d]
    print(f"{len(results) - len(different)} of {len(results)} pages match")
    for path, diffs in different[: args.show]:
        for name, diff in diffs[:2]:
            print(f"\n== {path} (after: {name}; {len(diff)} diff lines)")
            print("\n".join(diff[: args.lines]))
    if len(different) > args.show:
        print(f"\n... and {len(different) - args.show} more differing pages:")
        for path, _ in different[args.show : args.show + 10]:
            print(f"  {path}")
    return 1 if different else 0


def cmd_shots(args):
    import asyncio

    from PIL import Image, ImageChops
    from playwright.async_api import async_playwright

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    paths = args.paths or load_paths(args)

    async def take(page, url, target, wait_for):
        await page.goto(url, wait_until="networkidle", timeout=90000)
        if wait_for:
            await page.wait_for_selector(wait_for, timeout=60000)
        await page.wait_for_timeout(args.settle_ms)
        await page.screenshot(path=str(target), full_page=True)

    async def run():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                executable_path=args.chromium or None
            )
            rows = []
            for path in paths:
                for width in args.widths:
                    page = await browser.new_page(
                        viewport={"width": width, "height": 900}
                    )
                    slug = (path.strip("/").replace("/", "_") or "root") + f"_{width}"
                    ref_file = out / f"{slug}_reference.png"
                    new_file = out / f"{slug}_django.png"
                    await take(page, args.reference + path, ref_file, args.wait_for)
                    await take(page, args.base + path, new_file, args.wait_for)
                    await page.close()
                    ref = Image.open(ref_file).convert("RGB")
                    new = Image.open(new_file).convert("RGB")
                    height = min(ref.height, new.height)
                    box = (0, 0, min(ref.width, new.width), height)
                    diff = ImageChops.difference(ref.crop(box), new.crop(box))
                    red, green, blue = diff.split()
                    changed = ImageChops.lighter(ImageChops.lighter(red, green), blue)
                    differing = diff.width * diff.height - changed.histogram()[0]
                    rows.append(
                        (path, width, ref.size, new.size, differing, diff.getbbox())
                    )
                    print(
                        f"{path} @{width}: reference={ref.size} django={new.size} "
                        f"differing_pixels={differing} bbox={diff.getbbox()}"
                    )
            await browser.close()
            return rows

    asyncio.run(run())


def build_parser():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inventory = sub.add_parser("inventory", help="list the pages of a Gatsby build")
    inventory.add_argument("--public", required=True, help="the build's public/ dir")
    inventory.add_argument("--out", required=True)
    inventory.set_defaults(run=cmd_inventory)

    def add_selection(p):
        p.add_argument("--inventory", help="the page list from `inventory`")
        p.add_argument("--only", help="only paths starting with this prefix")
        p.add_argument("--limit", type=int, help="check an evenly spaced sample")
        p.add_argument("--workers", type=int, default=8)
        p.add_argument("--show", type=int, default=5, help="problems to print")

    urls = sub.add_parser("urls", help="check that every page returns 200")
    add_selection(urls)
    urls.add_argument("--base", required=True, help="the Django server's URL")
    urls.set_defaults(run=cmd_urls)

    dom = sub.add_parser("dom", help="compare the pages' structure and text")
    add_selection(dom)
    dom.add_argument("--reference", required=True, help="the Gatsby build's URL")
    dom.add_argument("--base", required=True, help="the Django server's URL")
    dom.add_argument("--ignore", action="append", help="CSS selector to ignore")
    dom.add_argument("--lines", type=int, default=30, help="diff lines per page")
    dom.set_defaults(run=cmd_dom)

    rendered = sub.add_parser(
        "rendered", help="compare the pages after scripts ran (and after clicks)"
    )
    add_selection(rendered)
    rendered.add_argument(
        "paths", nargs="*", help="paths to compare (or use --inventory)"
    )
    rendered.add_argument("--reference", required=True)
    rendered.add_argument("--base", required=True)
    rendered.add_argument("--ignore", action="append", help="CSS selector to ignore")
    rendered.add_argument(
        "--wait-for",
        default="#hebText",
        help="CSS selector that signals the page is ready",
    )
    rendered.add_argument(
        "--step",
        action="append",
        help="Playwright selector to click, in order (repeatable)",
    )
    rendered.add_argument("--settle-ms", type=int, default=250)
    rendered.add_argument("--lines", type=int, default=30)
    rendered.add_argument("--chromium", help="path to a Chromium executable")
    rendered.set_defaults(run=cmd_rendered)

    shots = sub.add_parser("shots", help="compare full-page screenshots")
    shots.add_argument("--inventory")
    shots.add_argument("--only")
    shots.add_argument("--limit", type=int)
    shots.add_argument("paths", nargs="*", help="paths to compare (or use --inventory)")
    shots.add_argument("--reference", required=True)
    shots.add_argument("--base", required=True)
    shots.add_argument("--out", required=True, help="where to write the screenshots")
    shots.add_argument("--widths", type=int, nargs="+", default=[1280, 390])
    shots.add_argument("--wait-for", help="CSS selector to wait for on both pages")
    shots.add_argument("--settle-ms", type=int, default=600)
    shots.add_argument("--chromium", help="path to a Chromium executable")
    shots.set_defaults(run=cmd_shots)
    return parser


def main():
    args = build_parser().parse_args()
    if args.command == "shots" and not (args.paths or args.inventory):
        print("shots needs paths or --inventory", file=sys.stderr)
        return 2
    return args.run(args) or 0


if __name__ == "__main__":
    sys.exit(main())
