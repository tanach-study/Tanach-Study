"""The home page's Today block: today's two perakim and one tap to start.

The page is cached and shared by every visitor, so nothing here depends on who is
asking. The plan is the daily Tanach every learner shares (`daily_plan`), the same
one the signed-in Today page shows, and the day is worked out the same way: New
York's, with a new day released at 05:00.
"""

import datetime

from django.conf import settings
from django.utils import timezone
from hdate import HDate

from tssite.catalog.api import catalog
from tssite.core.paths import perek_path
from tssite.schedules.api import daily_plan

from .common import Context
from .daf_yomi_card import daf_yomi_card

# The same day as the signed-in Today page (web/views/today.py): New York with no
# daylight saving, and a new day released at 05:00 there. Kept here because that
# module imports this one's package (marketing), so importing it would be circular.
NEW_YORK = datetime.timezone(datetime.timedelta(hours=-4))
RELEASE_HOUR = 5

START_URL = "/tanach-study/"
SCHEDULES_URL = "/schedules/"


def _now() -> datetime.datetime:
    """The time now (a function, so tests can set the clock)."""
    return timezone.now()


def learning_day() -> datetime.date:
    """Today's learning day: New York's date, rolling over at 05:00."""
    return (_now().astimezone(NEW_YORK) - datetime.timedelta(hours=RELEASE_HOUR)).date()


def today_block() -> Context:
    """What marketing/today.html shows (block type "today")."""
    day = learning_day()
    plan = daily_plan(day, settings.DAILY_TANACH_START)
    perakim: list[Context] = []
    for sefer, perek in plan.perakim:
        records = catalog.nach_perek_records(sefer, perek)
        if records:
            first = records[0]
            perakim.append(
                {
                    "label": f"{first.section_title or first.section} {first.unit}",
                    "url": perek_path(sefer, perek),
                }
            )
    return {
        "date": f"{day:%A, %B} {day.day}",
        "hebrew_date": HDate(day, hebrew=True).hebrew_date,
        "perakim": perakim,
        "note": plan.note,
        "daf_yomi": daf_yomi_card(day),
        "schedules_url": SCHEDULES_URL,
        "start_url": START_URL,
    }
