"""Anonymous play counts (spec 60; decision D-36).

`count_event` adds one play or one completion to a recording's row for the day
with an `F()` increment, so two requests at once never lose a count. Nothing
about the listener is stored. The caller (the beacon view) drops repeats and
bots before calling.
"""

import datetime
import re
import zoneinfo

from django.db import IntegrityError, transaction
from django.db.models import F

from tssite.media.models import DailyStat, Recording

STATS_ZONE = zoneinfo.ZoneInfo("America/New_York")
# One listen is counted as at most this many minutes (a stuck tab cannot inflate it)
MAX_MINUTES = 240

_BOTS = re.compile(
    r"bot|crawl|spider|slurp|preview|fetch|monitor|headless|python-requests|curl|wget"
    r"|httpclient|lighthouse|pingdom|uptime",
    re.IGNORECASE,
)


def looks_like_a_bot(user_agent: str) -> bool:
    return not user_agent.strip() or bool(_BOTS.search(user_agent))


def stats_day(now: datetime.datetime) -> datetime.date:
    """The day a count belongs to: the date in New York."""
    return now.astimezone(STATS_ZONE).date()


def count_event(
    recording_id: int, event: str, now: datetime.datetime, seconds: int = 0
) -> bool:
    """Add a play ("play") or a completion ("complete", with the seconds listened)
    to today's row. False if there is no such recording or event."""
    if event not in ("play", "complete"):
        return False
    if not Recording.objects.filter(id=recording_id).exists():
        return False
    day = stats_day(now)
    minutes = min(MAX_MINUTES, max(0, seconds) // 60) if event == "complete" else 0
    changes = (
        {"plays": F("plays") + 1}
        if event == "play"
        else {"completions": F("completions") + 1, "minutes": F("minutes") + minutes}
    )
    updated = DailyStat.objects.filter(day=day, recording_id=recording_id).update(
        **changes
    )
    if updated:
        return True
    try:
        with transaction.atomic():
            DailyStat.objects.create(
                day=day,
                recording_id=recording_id,
                plays=1 if event == "play" else 0,
                completions=0 if event == "play" else 1,
                minutes=minutes,
            )
    except IntegrityError:
        DailyStat.objects.filter(day=day, recording_id=recording_id).update(**changes)
    return True
