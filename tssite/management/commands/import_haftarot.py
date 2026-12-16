import datetime
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand, CommandParser
from pydantic import BaseModel, ConfigDict

from web.schemas import DATA_DIR

API = "https://www.sefaria.org/api/calendars?diaspora=1&timezone=UTC&year={y}&month={m}&day={d}"
SATURDAY = 5


class _Text(BaseModel):
    model_config = ConfigDict(extra="ignore")
    en: str


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: _Text
    displayValue: _Text


class _Calendar(BaseModel):
    model_config = ConfigDict(extra="ignore")
    calendar_items: list[_Item]


def _fetch(day: datetime.date, custom: str | None) -> _Calendar:
    url = API.format(y=day.year, m=day.month, d=day.day)
    if custom:
        url += f"&custom={custom}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return _Calendar.model_validate_json(response.read())
        except OSError:
            time.sleep(2**attempt)
    raise OSError(f"Sefaria did not answer for {url}")


def _haftara(items: list[_Item], sephardic: bool) -> str | None:
    """Sefaria titles the haftarah "Haftarah" when every custom reads it, and
    "Haftarah (S)" for the Sephardic reading when it differs."""
    wanted = "Haftarah (S)" if sephardic else "Haftarah"
    for item in items:
        if item.title.en == wanted:
            return item.displayValue.en
    return None


def _parasha(items: list[_Item]) -> str | None:
    return next(
        (i.displayValue.en for i in items if i.title.en == "Parashat Hashavua"), None
    )


class Command(BaseCommand):
    help = (
        "Copy each Shabbat's haftarah (Ashkenazi and Sephardic) from Sefaria's "
        "calendar API into web/data/haftarot.json, with a source record. Run it by "
        "hand and commit the file; the app never calls Sefaria."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--first-year", type=int, default=2026)
        parser.add_argument("--last-year", type=int, default=2030)

    def handle(
        self, *args: object, first_year: int, last_year: int, **options: object
    ) -> None:
        day = datetime.date(first_year, 1, 1)
        day += datetime.timedelta(days=(SATURDAY - day.weekday()) % 7)
        shabbatot: list[datetime.date] = []
        while day.year <= last_year:
            shabbatot.append(day)
            day += datetime.timedelta(days=7)

        def both(day: datetime.date) -> tuple[_Calendar, _Calendar]:
            return _fetch(day, None), _fetch(day, "sephardi")

        rows: dict[str, dict[str, str]] = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for day, (ashkenazi, sephardi) in zip(
                shabbatot, pool.map(both, shabbatot), strict=True
            ):
                parasha = _parasha(ashkenazi.calendar_items)
                first = _haftara(ashkenazi.calendar_items, False)
                if parasha is None or first is None:
                    continue  # a holiday reading or no haftarah listed
                rows[day.isoformat()] = {
                    "parasha": parasha,
                    "ashkenazi": first,
                    "sephardic": _haftara(sephardi.calendar_items, True) or first,
                }
        data = {
            "source": {
                "name": "Sefaria",
                "url": "https://www.sefaria.org/api/calendars",
                "note": (
                    "Verse references only, from the calendar API (diaspora). The "
                    "Ashkenazi reading is Sefaria's 'Haftarah'; the Sephardic one is "
                    "its 'Haftarah (S)' where it differs. Sefaria has no other custom, "
                    "and its calendar ends in 2030."
                ),
                "imported_on": datetime.date.today().isoformat(),
            },
            "first": shabbatot[0].isoformat(),
            "last": max(rows),
            "shabbatot": rows,
        }
        with open(DATA_DIR / "haftarot.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
            f.write("\n")
        self.stdout.write(f"{len(rows)} Shabbatot of {len(shabbatot)}")
