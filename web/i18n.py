"""The Hebrew interface's addresses (spec 38) and the sefer/perek headings
used on Hebrew pages.

A public page has one address per language: /library/ and /he/library/. The
language is in the address (never a cookie or a header) so a CDN can keep one
copy of each. These helpers turn one into the other, and only claim an address
for a language when a route really exists there.
"""

from functools import lru_cache

from django.conf import settings
from django.urls import Resolver404, resolve
from django.utils import translation
from django.utils.translation import gettext

from tssite.library.api import SEFER_NAMES, gematriya, hebrew_book_name

HEBREW = "he"
PREFIX = "/he"


def is_hebrew_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def english_path(path: str) -> str:
    """/he/library/ -> /library/ (an English address is returned as it is)."""
    if not is_hebrew_path(path):
        return path
    return path[len(PREFIX) :] or "/"


@lru_cache(maxsize=4096)
def _exists(path: str, language: str) -> bool:
    with translation.override(language):
        try:
            resolve(path)
        except Resolver404:
            return False
    return True


def hebrew_path(path: str) -> str | None:
    """The Hebrew address of a page, or None if the page has none (it is not
    translated, is private, or the Hebrew interface is off)."""
    if not settings.HEBREW_INTERFACE_ENABLED:
        return None
    candidate = PREFIX + english_path(path)
    return candidate if _exists(candidate, HEBREW) else None


def localized(href: str) -> str:
    """`href` (a site path) in the language being shown: with /he in front when
    the Hebrew interface is on and the page has a Hebrew address."""
    if translation.get_language() != HEBREW or not href.startswith("/"):
        return href
    before_fragment, hash_sep, fragment = href.partition("#")
    path, query_sep, query = before_fragment.partition("?")
    found = hebrew_path(path)
    if found is None:
        return href
    return found + query_sep + query + hash_sep + fragment


def book_name_in_language(slug: str, english_title: str) -> str:
    """The sefer's name in the language being shown (library Hebrew, or the
    English title already used on the page)."""
    if translation.get_language() == HEBREW:
        return hebrew_book_name(slug) or SEFER_NAMES.get(slug, "") or english_title
    return english_title


def sefer_heading(slug: str, english_title: str) -> str:
    """'Sefer Shofetim', or 'ספר שופטים' when the page is in Hebrew."""
    return gettext("Sefer %(sefer)s") % {
        "sefer": book_name_in_language(slug, english_title)
    }


def perek_heading(slug: str, english_title: str, perek: int | str) -> str:
    """'Sefer Shofetim Perek 6', or 'ספר שופטים פרק ו׳' when the page is in Hebrew.

    The Hebrew numeral uses the site's usual gematriya (with geresh).
    """
    name = book_name_in_language(slug, english_title)
    number = (
        gematriya(int(perek))
        if translation.get_language() == HEBREW and str(perek).isdigit()
        else str(perek)
    )
    return gettext("Sefer %(sefer)s Perek %(perek)s") % {
        "sefer": name,
        "perek": number,
    }
