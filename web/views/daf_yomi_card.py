"""Today's Daf Yomi, as a card: the worldwide daf (from Hebcal's cycle) and the
recording to start it with, R. Joseph Salem's Sephardic reading when the site has
it.

The Today block on the home page, the Daf landing and the signed-in Today page (My
Learning) all show it. The cycle is a data file read once per process
(`tssite.schedules.daf_yomi`), so nothing here calls Hebcal.
"""

import datetime
from dataclasses import dataclass

from tssite.catalog.api import talmud
from tssite.people.api import display_name
from tssite.schedules.api import daf_yomi


@dataclass(frozen=True)
class DafYomiCard:
    label: str  # "Temurah 10"
    hebrew: str  # "תמורה י׳"
    url: str  # the daf's page, or its text on Sefaria when it has no recording
    recorded: bool
    teacher: str  # who reads the first recording ("" for none)
    sefaria_url: str


def daf_yomi_card(day: datetime.date) -> DafYomiCard:
    today = daf_yomi(day)
    known = talmud.DAF_YOMI_MASECHTOT.get(today.masechet)
    sefaria_url = talmud.daf_yomi_sefaria(today.masechet, today.daf)
    records = talmud.daf_yomi_records(today.masechet, today.daf)
    first = records[0] if records else None
    teacher = first.teacher if first else None
    return DafYomiCard(
        label=f"{known.title if known else today.masechet} {today.daf}",
        hebrew=today.hebrew_label,
        url=(
            talmud.daf_path(first.seder, first.masechet, str(first.daf))
            if first
            else sefaria_url
        ),
        recorded=first is not None,
        teacher=(
            display_name(teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ""
        ),
        sefaria_url=sefaria_url,
    )
