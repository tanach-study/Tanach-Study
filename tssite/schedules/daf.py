"""Daf Yomi: the day's daf from the cycle, every day (Shabbat and Yom Tov too),
with R. Joseph Salem's recording first."""

import datetime

from tssite.catalog.api import talmud
from tssite.schedules.days import DayKind, DayPlan
from tssite.schedules.tracks import Track, register


def daf_yomi_day(day: datetime.date, calendar: str = "diaspora") -> DayPlan:
    """The cycle is the same in and outside Israel."""
    masechet, daf = talmud.daf_yomi(day)
    label = f"{talmud.daf_label(masechet, daf)} ({talmud.daf_label_he(masechet, daf)})"
    step = talmud.daf_step(masechet, daf)
    if step is None:
        return DayPlan(
            day,
            DayKind.LEARN,
            (),
            0,
            0,
            note=f"Today's daf is {label}: not in the archive yet; read it on Sefaria.",
        )
    return DayPlan(day, DayKind.LEARN, (step,), 0, 0, note=f"Today's daf: {label}.")


DAF_YOMI = register(
    Track(
        "daf-yomi",
        "Daf Yomi",
        "דף יומי",
        "The worldwide daf a day, every day, with R. Joseph Salem's Sephardic reading.",
        ("talmud",),
        program="talmud",
        unit_kind="daf",
        day_plan=daf_yomi_day,
        personal=False,
    )
)
