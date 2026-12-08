"""Go deeper on the perek page (Track E): quick insights and the teachers'
anthology (spec 65). Each part has its own setting and is empty while off, so
the page is unchanged. Everything here comes from files and published rows,
never from who is asking: the perek page stays the same for every visitor."""

from django.conf import settings

from tssite.content.api import (
    PerekInsights,
    insights_for,
    overlays_for,
    references_for,
)
from tssite.core.paths import perek_path
from tssite.library.api import parallels, sefaria_url

from .common import Context

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


def go_deeper_context(sefer: str, perek: str) -> Context:
    insights = (
        insights_for(sefer, perek, NACH)
        if settings.INSIGHTS_ANTHOLOGY_ENABLED
        else PerekInsights()
    )
    other_places = (
        parallels.parallels_for(sefer, perek)
        if settings.PARALLELS_ENABLED
        else parallels.PerekParallels()
    )
    structures = (
        overlays_for(sefer, perek, NACH) if settings.STRUCTURE_OVERLAYS_ENABLED else []
    )
    references = (
        references_for(sefer, perek, NACH) if settings.PASUK_REFERENCES_ENABLED else []
    )
    return {
        # This pasuk is discussed in … (spec 80, J27d)
        "pasuk_references": references,
        # Structure overlays (spec 67): drawn over the text, not in Go deeper
        "structures": structures,
        "structures_data": [
            {
                "id": o.id,
                "title": o.title,
                "source": o.source_name,
                "url": o.source_url,
                "credit": o.credit,
                "segments": list(o.segments),
            }
            for o in structures
        ],
        "insights": insights,
        "other_places": other_places,
        "other_places_rows": [
            {"p": place, "url": _place_url(place)} for place in other_places.places
        ],
        # J11b (spec 80): the gloss under the word the טעמים playback highlights
        "linear_follow_enabled": settings.LINEAR_FOLLOW_ENABLED,
        "alhatorah_lab_url": settings.ALHATORAH_LAB_URL,
        "go_deeper": bool(insights or other_places or references),
    }


TORAH = ("bereshit", "shemot", "vayikra", "bemidbar", "devarim")


def _place_url(place: parallels.ParallelView) -> str:
    """Where an other place opens: our perek page for Nach, Sefaria for the
    Torah (whose perakim have no page of their own here)."""
    if place.there_sefer in TORAH:
        return sefaria_url(place.there_sefer, str(place.there_chapter)) or ""
    return perek_path(place.there_sefer, str(place.there_chapter))
