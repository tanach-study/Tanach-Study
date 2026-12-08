from django.conf import settings
from django.http import HttpRequest
from django.utils import translation

from .i18n import english_path, hebrew_path, is_hebrew_path
from .views.front_door import door_context
from .views.marketing import chrome


def site_chrome(request: HttpRequest) -> dict[str, object]:
    """The menu and CDN address marketing/base.html needs, for every template.

    That includes allauth's pages, which no view of ours renders. It must never
    read request.user: the pages built on this layout are cached and shared.
    """
    return {
        **chrome(request),
        **door_context(),
        "see_it_enabled": settings.SEE_IT_ENABLED,
        # A link to a moment in a class (#t=..&r=..) seeks its player (seek.js)
        "transcript_seek_enabled": settings.TRANSCRIPT_SEARCH_ENABLED
        or settings.TRANSCRIPT_PLAYER_ENABLED,
        # The live transcript panel (spec 48): its script and styles
        "transcript_player_enabled": settings.TRANSCRIPT_PLAYER_ENABLED,
        # Follow the pasuk while a class plays (spec 49)
        "pasuk_follow_enabled": settings.PASUK_FOLLOW_ENABLED,
        # Word by word with the טעמים (spec 50)
        "teamim_word_follow_enabled": settings.TEAMIM_WORD_FOLLOW_ENABLED,
        "offline_downloads_enabled": settings.OFFLINE_DOWNLOADS_ENABLED,
    }


def sefaria_linker(request: HttpRequest) -> dict[str, object]:
    """Whether the pages that have prose load Sefaria's citation linker."""
    return {"sefaria_linker_enabled": settings.SEFARIA_LINKER_ENABLED}


def interface_language(request: HttpRequest) -> dict[str, object]:
    """The language and direction of the page, the switch to the other language
    and the `hreflang` alternates (spec 38).

    Everything here comes from the address, never from the visitor, so cached
    pages stay the same for everyone. A page with no Hebrew address (private
    pages, the print pages, data) gets no switch.
    """
    language = translation.get_language() or "en"
    rtl = language == "he"
    context: dict[str, object] = {
        "ui_lang": language,
        "ui_dir": "rtl" if rtl else "ltr",
        "hebrew_interface": settings.HEBREW_INTERFACE_ENABLED,
        "language_switch": None,
        "alternates": [],
    }
    if not settings.HEBREW_INTERFACE_ENABLED:
        return context
    path = request.path_info
    english = english_path(path)
    hebrew = hebrew_path(english)
    if hebrew is None:
        return context
    other = english if is_hebrew_path(path) else hebrew
    context["language_switch"] = {
        "url": other,
        "label": "English" if rtl else "עברית",
        "lang": "en" if rtl else "he",
    }
    context["alternates"] = [
        ("en", request.build_absolute_uri(english)),
        ("he", request.build_absolute_uri(hebrew)),
        ("x-default", request.build_absolute_uri(english)),
    ]
    return context


def stats_beacon(request: HttpRequest) -> dict[str, object]:
    """Whether pages load the anonymous play counter (spec 60, D-36)."""
    return {"stats_beacon_enabled": settings.STATS_BEACON_ENABLED}
