"""The Hebrew interface's addresses (spec 38).

A public page has one address per language: /library/ and /he/library/. The
language is in the address (never a cookie or a header) so a CDN can keep one
copy of each. These helpers turn one into the other, and only claim an address
for a language when a route really exists there.
"""

from functools import lru_cache

from django.conf import settings
from django.urls import Resolver404, resolve
from django.utils import translation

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
