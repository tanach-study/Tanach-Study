"""Go deeper on the perek page (Track E): quick insights and the teachers'
anthology (spec 65). Each part has its own setting and is empty while off, so
the page is unchanged. Everything here comes from files and published rows,
never from who is asking: the perek page stays the same for every visitor."""

from django.conf import settings

from tssite.content.api import PerekInsights, insights_for

from .common import Context

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")


def go_deeper_context(sefer: str, perek: str) -> Context:
    insights = (
        insights_for(sefer, perek, NACH)
        if settings.INSIGHTS_ANTHOLOGY_ENABLED
        else PerekInsights()
    )
    return {
        "insights": insights,
        "go_deeper": bool(insights),
    }
