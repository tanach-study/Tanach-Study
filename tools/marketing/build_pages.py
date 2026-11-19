#!/usr/bin/env python3
"""Lift the Squarespace marketing site into Django templates.

Reads the rendered HTML of every page in the Squarespace sitemap and writes:

* ``web/templates/marketing/pages/<key>.html``: the page content
* ``web/templates/marketing/partials/{header,footer}.html``: shared chrome
* ``web/data/marketing/pages.json``: per-page metadata (title, SEO tags, body
  classes, stylesheets)
* ``web/static/web/marketing/css/``: the stylesheets the pages use

Images are rewritten to the CDN using ``asset-manifest.json`` (source URL to
path under ``CDN_BASE_URL``). Squarespace's JavaScript is dropped; a small
``marketing.js`` replaces the bits that matter (menu, forms, video).

Usage (needs network access to www.tanachstudy.com and Squarespace's CDNs):

    uv run python tools/marketing/build_pages.py [--cache DIR] [--only PATH ...]

The output is committed; run this only to refresh it from Squarespace.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

from bs4 import BeautifulSoup, Comment

ROOT = Path(__file__).resolve().parent.parent.parent
SITE = "https://www.tanachstudy.com"
MANIFEST = json.loads((Path(__file__).parent / "asset-manifest.json").read_text())
TEMPLATES = ROOT / "web" / "templates" / "marketing"
CSS_DIR = ROOT / "web" / "static" / "web" / "marketing" / "css"
DATA_FILE = ROOT / "web" / "data" / "marketing" / "pages.json"

# Squarespace page paths that are not nav links but belong to the home page
HOME_PATHS = {"/home": "home"}


def fetch(url, cache):
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / hashlib.sha1(url.encode()).hexdigest()
    if f.exists():
        return f.read_bytes()
    data = subprocess.run(
        ["curl", "-sSf", "-m", "90", "-L", url], capture_output=True, check=True
    ).stdout
    f.write_bytes(data)
    return data


def page_key(path):
    if path in ("/", "/home"):
        return "home"
    return path.strip("/").replace("/", "__")


def normalize_asset(url):
    """Squarespace image URL without query string, as a manifest key."""
    url = url.strip()
    if url.startswith("//"):
        url = "https:" + url
    url = url.split("?")[0].rstrip("/")
    return url


def cdn_path_for(url):
    url = normalize_asset(url)
    for candidate in (
        url,
        url.replace("https://", "http://"),
        url.replace("http://", "https://"),
    ):
        if candidate in MANIFEST:
            return MANIFEST[candidate]
    # Squarespace sometimes percent-encodes differently from the manifest
    unq = urllib.parse.unquote_plus(url)
    for k, v in MANIFEST.items():
        if urllib.parse.unquote_plus(k.split("?")[0]).replace(
            "http://", "https://"
        ) == unq.replace("http://", "https://"):
            return v
    return None


MISSING = set()


def cdn_url(url):
    path = cdn_path_for(url)
    if not path:
        if "squarespace" in url:
            MISSING.add(url)
        return url
    return "{{ cdn_base_url }}/" + path


FONT_SWAP = [("futura-pt", "Jost")]


def swap_fonts(text):
    for old, new in FONT_SWAP:
        text = text.replace(old, new)
    return text


def local_link(href):
    """Make a link to our own site relative, with a trailing slash."""
    if not href:
        return href
    m = re.match(
        r"^(?:https?:)?//(?:(?:www\.|app\.)?tanachstudy\.com|tanachstudy\.squarespace\.com)(/[^#?]*)?([?#].*)?$",
        href,
    )
    if m:
        path, rest = m.group(1) or "/", m.group(2) or ""
    elif href.startswith("/") and not href.startswith("//"):
        m2 = re.match(r"^([^#?]*)([?#].*)?$", href)
        path, rest = m2.group(1), m2.group(2) or ""
    else:
        return href
    if path == "/home":
        path = "/"
    # On Squarespace these pointed at the Django app's Sedarim list, which is
    # now /mishna-study/parts/ ("/mishna-study/" is the landing page)
    if path.rstrip("/") == "/mishna-study" and m and "app.tanachstudy.com" in href:
        path = "/mishna-study/parts/"
    if not path.endswith("/") and "." not in path.rsplit("/", 1)[-1]:
        path += "/"
    return path + rest


def vendor_css(url, cache):
    """Download a stylesheet into the static dir; return its file name."""
    url = url.replace("&amp;", "&")
    if url.startswith("//"):
        url = "https:" + url
    base = url.split("?")[0].rsplit("/", 1)[-1]
    css = fetch(url, cache).decode("utf-8")
    css = swap_fonts(css)
    # The editor-only icon fonts live on Squarespace's CDN; nothing on the
    # public pages uses them
    css = re.sub(
        r"@font-face\{font-family:'(?:squarespace-ui-font|social-icon-font)'[^}]*\}",
        "",
        css,
    )
    # Editor icons and the old play button, hosted by Squarespace; the play
    # button is redrawn in marketing.css
    css = re.sub(
        r"url\((['\"]?)(?:https?:)?//assets\.squarespace\.com[^)]*\)",
        'url("data:,")',
        css,
    )
    # Named by content, so identical versions of a stylesheet share one file
    name = hashlib.sha1(css.encode()).hexdigest()[:6] + "-" + base
    out = CSS_DIR / name
    if not out.exists():
        CSS_DIR.mkdir(parents=True, exist_ok=True)
        out.write_text(css, encoding="utf-8")
    return name


def clean_tree(root):
    """Strip scripts, comments and Squarespace-only plumbing from a subtree."""
    for t in root.find_all(["script", "noscript"]):
        # The Donorbox widget script resizes the donation frame
        if t.name == "script" and "donorbox.org/" in (t.get("src") or ""):
            continue
        t.decompose()
    # An iframe that is never closed makes the browser swallow the rest of the
    # page as its fallback text (the map page does this); keep only the frame
    for frame in root.find_all("iframe"):
        frame.clear()
    for c in root.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for el in root.find_all(True):
        for attr in list(el.attrs):
            if attr.startswith("data-") and attr in (
                "data-controller",
                "data-controllers-bound",
                "data-sqsp-block-id",
                "data-first-focusable-element",
                "data-current-styles",
                "data-language-picker",
                "data-block-css",
                "data-block-scripts",
            ):
                del el.attrs[attr]
        if el.name == "use":
            for attr in ("href", "xlink:href"):
                v = el.get(attr)
                if v and "#" in v:
                    el[attr] = "#" + v.split("#", 1)[1]


# Components Squarespace builds in the browser; their server HTML is empty
DYNAMIC = (
    "website.components.form",
    "website.components.blogList",
    "website.components.eventsList",
    "website.components.video",
)


def rendered_blocks(url, cache):
    """Rendered HTML of the dynamic components on a page (needs Playwright)."""
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / ("blocks-" + hashlib.sha1(url.encode()).hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text())
    root = subprocess.run(
        ["npm", "root", "-g"], capture_output=True, text=True, check=True
    ).stdout.strip()
    env = {**os.environ, "NODE_PATH": root}
    out = subprocess.run(
        ["node", str(Path(__file__).parent / "render_blocks.cjs"), url, *DYNAMIC],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout
    f.write_text(out)
    return json.loads(out)


def fill_dynamic(soup, url, cache):
    """Replace the empty dynamic components with their rendered markup."""
    present = [
        el
        for el in soup.find_all(attrs={"data-definition-name": True})
        if el["data-definition-name"] in DYNAMIC
    ]
    if not present:
        return [], []
    result = rendered_blocks(url, cache)
    rendered = result["blocks"]
    # CSS the components inject at run time (hashed class names)
    known = {st.get_text().strip() for st in soup.find_all("style")}
    extra = [t for t in result["styles"] if t.strip() and t.strip() not in known]
    raw_links = {
        urllib.parse.urljoin(url, link.get("href", ""))
        for link in soup.find_all("link", rel="stylesheet")
    }
    links = [
        u
        for u in result["links"]
        if u not in raw_links and "tanachstudy.com" not in u and "fontawesome" not in u
    ]
    if len(rendered) != len(present):
        print(
            f"warning: {url}: {len(present)} dynamic blocks, {len(rendered)} rendered",
            file=sys.stderr,
        )
    for el, block in zip(present, rendered, strict=False):
        content = el.select_one(".sqs-block-content") or el
        content.clear()
        content.append(BeautifulSoup(block["html"], "lxml").body)
        content.body.unwrap()
    return extra, links


def fix_videos(root):
    """Keep Squarespace's click-to-play video: a thumbnail with a play button.

    The wrapper's data-html holds the player iframe; marketing.js swaps it in
    when the thumbnail is clicked. Wrappers Squarespace never turned into
    thumbnails get the iframe straight away.
    """
    for wrap in root.find_all(class_="sqs-video-wrapper"):
        raw = wrap.get("data-html")
        if not raw:
            continue
        overlay = wrap.find(class_="sqs-video-overlay")
        if overlay:
            img = overlay.find("img")
            if img:
                # Squarespace sized the thumbnail in pixels for the window it
                # was measured in; CSS (marketing.css) covers the frame instead
                img.attrs.pop("style", None)
            overlay.attrs.pop("style", None)
            continue
        frame = BeautifulSoup(raw, "lxml").find("iframe")
        if not frame:
            continue
        src = frame.get("src", "")
        frame["src"] = ("https:" + src) if src.startswith("//") else src
        frame["loading"] = "lazy"
        frame["title"] = "Video"
        frame.attrs.pop("scrolling", None)
        wrap.clear()
        wrap.append(frame)
        for a in ("data-html", "data-localized", "data-config-loading"):
            wrap.attrs.pop(a, None)


def fix_images(root):
    for img in root.find_all("img"):
        src = img.get("data-src") or img.get("src")
        if src:
            img["src"] = cdn_url(src)
        for a in ("srcset", "data-srcset", "data-src", "data-load", "sizes"):
            img.attrs.pop(a, None)
        if img.get("data-image"):
            img["data-image"] = cdn_url(img["data-image"])
            classes = img.get("class", [])
            if "loaded" not in classes:
                classes.append("loaded")
            img["class"] = classes
        focal = img.get("data-image-focal-point")
        if focal and "style" not in img.attrs and img.get("data-image-dimensions"):
            try:
                x, y = (float(v) * 100 for v in focal.split(","))
                img["style"] = f"object-position: {x:g}% {y:g}%"
            except ValueError:
                pass
        img.attrs.pop("loading", None)
    for tag in root.find_all(style=True):
        style = tag["style"]

        def repl(m):
            return "url(" + cdn_url(m.group(1).strip("'\"")) + ")"

        tag["style"] = re.sub(r"url\(([^)]+)\)", repl, style)


CONTACT_EMAIL = "info@tanachstudy.com"


def fix_links(root, mailto=False):
    for a in root.find_all("a", href=True):
        if "squarespace-cdn.com" in a["href"] or "static1.squarespace.com" in a["href"]:
            a["href"] = cdn_url(a["href"])
        else:
            a["href"] = local_link(a["href"])
    for f in root.find_all("form"):
        f.attrs.pop("action", None)
        f.attrs.pop("onsubmit", None)
        if mailto:
            # No mail service yet: submitting opens the visitor's mail app
            f["data-mailto"] = CONTACT_EMAIL
        else:
            f["data-dead-form"] = ""


def fix_text(html):
    html = swap_fonts(html)
    html = html.replace("&#39;", "'") if False else html
    return html


def jinja_safe(html):
    """Stop Django from reading Squarespace's braces as template syntax."""
    html = html.replace("{%", "{% templatetag openblock %}")
    # Keep our own {{ cdn_base_url }} while escaping everything else
    parts = re.split(r"(\{\{ cdn_base_url \}\})", html)
    out = []
    for p in parts:
        if p == "{{ cdn_base_url }}":
            out.append(p)
        else:
            out.append(p.replace("{{", "{% templatetag openvariable %}"))
    return "".join(out)


def build_page(path, cache, shared):
    url = SITE + path
    html = fetch(url, cache).decode("utf-8")
    soup = BeautifulSoup(html, "lxml")
    head = soup.head

    def meta(prop, attr="property"):
        t = head.find("meta", attrs={attr: prop})
        return t.get("content") if t else None

    info = {
        "path": "/" if path == "/home" else path.rstrip("/") + "/",
        "title": soup.title.get_text().strip() if soup.title else "",
        "description": meta("description", "name"),
        "og": {
            k: meta("og:" + k)
            for k in ("site_name", "title", "type", "description", "image")
            if meta("og:" + k)
        },
        "body_id": soup.body.get("id"),
        "body_class": " ".join(soup.body.get("class", [])),
    }
    og_image = info["og"].pop("image", None)
    if og_image:
        path_ = cdn_path_for(og_image)
        if path_:
            info["og_image"] = path_
        else:
            MISSING.add(og_image)
    css = []
    for link in head.find_all("link", rel="stylesheet"):
        href = link.get("href", "")
        if "tanachstudy.com" in href or "fontawesome" in href:
            continue
        css.append(vendor_css(href, cache))
    info["css"] = css
    head_styles = []
    for st in head.find_all("style"):
        text = st.get_text()
        text = re.sub(
            r"url\((['\"]?)(https?:)?//[^)]*(squarespace|typekit|sqspcdn)[^)]*\)",
            "none",
            text,
        )
        head_styles.append(swap_fonts(text))
    info["_head_styles"] = head_styles

    body = soup.body
    main = body.find("main", id="page")
    extra_styles, extra_links = fill_dynamic(soup, url, cache)
    info["_head_styles"] += [swap_fonts(t) for t in extra_styles]
    info["css"] += [vendor_css(u, cache) for u in extra_links]
    clean_tree(main)
    fix_videos(main)
    fix_images(main)
    fix_links(main, mailto=path == "/contact")

    if not shared:
        header = body.find("header", id="header")
        footer = body.find("footer", id="footer-sections")
        for part in (header, footer):
            clean_tree(part)
            fix_images(part)
            fix_links(part)
        shared["header"] = header
        shared["footer"] = footer
        shared["sprite"] = body.find("svg", attrs={"data-usage": "social-icons-svg"})

    return info, main


def write_template(key, info, main):
    TEMPLATES.joinpath("pages").mkdir(parents=True, exist_ok=True)
    styles = "\n".join(f"<style>{s}</style>" for s in info["_head_styles"] if s.strip())
    html = (
        '{% extends "marketing/base.html" %}\n'
        "{% block head_styles %}\n" + jinja_safe(styles) + "\n{% endblock %}\n"
        "{% block content %}\n"
        + jinja_safe(fix_text(main.decode_contents()))
        + "\n{% endblock %}\n"
    )
    (TEMPLATES / "pages" / f"{key}.html").write_text(html, encoding="utf-8")


NAV = [
    ("/", "Home", "home"),
    ("/about/", "About", "about"),
    ("/signup/", "Sign Up", "signup"),
    ("/events/", "Events", "events"),
    ("/donate/", "Donate", "donate"),
    ("/contact/", "Contact", "contact"),
]


def write_shared(shared):
    parts = TEMPLATES / "partials"
    parts.mkdir(parents=True, exist_ok=True)
    header = shared["header"]
    # aria-current follows the page (set by the template, not Squarespace)
    for a in header.find_all("a", attrs={"aria-current": True}):
        del a.attrs["aria-current"]
    for div in header.find_all("div", class_=True):
        classes = div["class"]
        stem = next(
            (c for c in ("header-nav-item", "header-menu-nav-item") if c in classes),
            None,
        )
        a = div.find("a", href=True)
        if not stem or not a:
            continue
        key = {href: key for href, _, key in NAV}.get(a["href"])
        classes = [c for c in classes if not c.endswith("--active")]
        if key:
            classes.append(f"__ACTIVE_{stem}_{key}__")
        div["class"] = classes
    html = jinja_safe(fix_text(str(header)))
    html = re.sub(
        r"__ACTIVE_([a-z-]+)_([a-z]+)__",
        lambda m: '{% if nav_current == "'
        + m.group(2)
        + '" %}'
        + m.group(1)
        + "--active{% endif %}",
        html,
    )
    for href, _label, key in NAV:
        pat = re.compile(r'(<a\s[^>]*href="' + re.escape(href) + r'"[^>]*?)(\s*>)')
        html = pat.sub(
            lambda m, key=key: m.group(1)
            + '{% if nav_current == "'
            + key
            + '" %} aria-current="page"{% endif %}'
            + m.group(2),
            html,
        )
    (parts / "header.html").write_text(html + "\n", encoding="utf-8")
    (parts / "sprite.html").write_text(str(shared["sprite"]) + "\n", encoding="utf-8")
    (parts / "footer.html").write_text(
        jinja_safe(fix_text(str(shared["footer"]))) + "\n", encoding="utf-8"
    )


def sitemap_paths(cache):
    xml = fetch(SITE + "/sitemap.xml", cache).decode()
    paths = [
        urllib.parse.urlparse(u).path or "/"
        for u in re.findall(r"<loc>([^<]+)</loc>", xml)
    ]
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/ts-marketing-cache")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    cache = Path(args.cache)
    paths = sitemap_paths(cache)
    if args.only:
        paths = [p for p in paths if p in args.only]
    shared = {}
    # With --only, keep the entries of the pages that are not rebuilt
    pages = (
        json.loads(DATA_FILE.read_text()) if args.only and DATA_FILE.exists() else {}
    )
    # The home page first: it supplies the shared header and footer
    paths.sort(key=lambda p: p != "/home")
    for path in paths:
        key = page_key(path)
        info, main_el = build_page(path, cache, shared)
        write_template(key, info, main_el)
        del info["_head_styles"]
        info["template"] = f"marketing/pages/{key}.html"
        pages[key] = info
        print("built", path, "->", key, file=sys.stderr)
    write_shared(shared)
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(pages, indent=1, sort_keys=True) + "\n")
    if MISSING:
        print(
            f"\n{len(MISSING)} image URLs not in the asset manifest:", file=sys.stderr
        )
        for u in sorted(MISSING):
            print("  ", u, file=sys.stderr)


if __name__ == "__main__":
    main()
