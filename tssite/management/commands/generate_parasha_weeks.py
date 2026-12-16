import datetime
import json
import re

from django.core.management.base import BaseCommand, CommandParser

from tssite.management.commands import _hebcal as hebcal
from tssite.schedules import parasha, weekly


def _text(value: hebcal.JsonValue) -> str:
    return value if isinstance(value, str) else ""


def _object(value: hebcal.JsonValue) -> hebcal.JsonObject:
    return value if isinstance(value, dict) else {}


# Vowels and cantillation, but not the maqaf (U+05BE) of a double parasha
_NIKUD = re.compile("[\u0591-\u05bd\u05bf-\u05c7]")


def plain_hebrew(text: str) -> str:
    """Hebrew without vowels and cantillation marks (Hebcal adds them)."""
    return _NIKUD.sub("", text)


def _aliyot(item: hebcal.JsonObject) -> list[str]:
    kriyah = _object(item.get("fullkriyah"))
    aliyot: list[str] = []
    for n in range(1, 8):
        aliyah = _object(kriyah.get(str(n)))
        if aliyah:
            aliyot.append(
                f"{_text(aliyah.get('k'))} {_text(aliyah.get('b'))}-{_text(aliyah.get('e'))}"
            )
    return aliyot


def weeks_from(items: list[hebcal.JsonObject]) -> list[parasha.Week]:
    """One week per Shabbat in the items: its parasha (or holiday)."""
    by_date: dict[str, list[hebcal.JsonObject]] = {}
    for item in items:
        by_date.setdefault(_text(item.get("date")), []).append(item)
    weeks: list[parasha.Week] = []
    for date in sorted(by_date):
        day = datetime.date.fromisoformat(date)
        if day.weekday() != 5:
            continue
        entries = by_date[date]
        shabbat = next((e for e in entries if e.get("type") == "shabbat"), None)
        if shabbat is None:
            holiday = next((e for e in entries if e.get("type") == "holiday"), None)
            if holiday is None:
                continue
            name = _object(holiday.get("name"))
            weeks.append(
                parasha.Week(
                    shabbat=day,
                    holiday_en=_text(name.get("en")),
                    holiday_he=plain_hebrew(_text(name.get("he"))),
                )
            )
            continue
        number = shabbat.get("parshaNum")
        numbers = number if isinstance(number, list) else [number]
        name = _object(shabbat.get("name"))
        ashkenazi = _text(shabbat.get("haftara"))
        sephardi = _text(shabbat.get("sephardic")) or ashkenazi
        weeks.append(
            parasha.Week(
                shabbat=day,
                parashot=[weekly.PARASHOT[int(str(n)) - 1] for n in numbers],
                name_en=_text(name.get("en")),
                name_he=plain_hebrew(_text(name.get("he"))),
                haftara_sephardi=sephardi,
                haftara_ashkenazi=ashkenazi,
                aliyot=_aliyot(shabbat),
            )
        )
    return weeks


def dump(data: parasha.WeeksFile) -> str:
    """The file, one week a line (small, and readable in a diff)."""
    plain = data.model_dump(mode="json")

    def line(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    head = ",\n".join(
        f" {line(k)}:{line(plain[k])}" for k in ("source", "first", "last")
    )
    calendars = ",\n".join(
        f" {line(name)}:[\n" + ",\n".join(f"  {line(w)}" for w in plain[name]) + "\n ]"
        for name in ("diaspora", "israel")
    )
    return "{\n" + head + ",\n" + calendars + "\n}\n"


class Command(BaseCommand):
    help = (
        "Write each Shabbat's parasha and haftara (diaspora and Israel) to "
        "tssite/schedules/data/parasha_weeks.json, from Hebcal (CC BY 4.0). Run "
        "it, and commit the file, when the tests say it is running out. It is the "
        "only thing that calls Hebcal; the site reads the file."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--first-year", type=int, default=parasha.FIRST_YEAR)
        parser.add_argument("--last-year", type=int, default=parasha.LAST_YEAR)

    def handle(
        self,
        *args: object,
        first_year: int,
        last_year: int,
        **options: object,
    ) -> None:
        source = hebcal.default_fetcher()
        first = datetime.date(first_year, 1, 1)
        last = datetime.date(last_year, 12, 31)
        calendars: dict[str, list[parasha.Week]] = {}
        for calendar, israel in (("diaspora", False), ("israel", True)):
            items: list[hebcal.JsonObject] = []
            for start, end in hebcal.windows(first, last):
                answer = source.get_json(hebcal.leyning_url(start, end, israel))
                found = answer.get("items")
                if isinstance(found, list):
                    items += [i for i in found if isinstance(i, dict)]
            calendars[calendar] = weeks_from(items)
        data = parasha.WeeksFile(
            source=hebcal.CREDIT,
            first=first,
            last=last,
            diaspora=calendars["diaspora"],
            israel=calendars["israel"],
        )
        with open(parasha.WEEKS_FILE, "w", encoding="utf-8") as f:
            f.write(dump(data))
        self.stdout.write(
            f"{len(data.diaspora)} diaspora and {len(data.israel)} Israel weeks, "
            f"{first_year} to {last_year}"
        )
