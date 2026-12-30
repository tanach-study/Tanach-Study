import datetime
import json

from django.core.management.base import BaseCommand, CommandParser

from tssite.management.commands import _hebcal as hebcal
from tssite.schedules import daf_yomi

_DAF = " דף "


def _text(value: hebcal.JsonValue) -> str:
    return value if isinstance(value, str) else ""


def runs_from(items: list[hebcal.JsonObject]) -> list[daf_yomi.Run]:
    """Hebcal's one item a day ("Temurah 10", "תמורה דף י׳") as runs of
    consecutive dapim of one masechet."""
    runs: list[daf_yomi.Run] = []
    for item in sorted(items, key=lambda i: _text(i.get("date"))):
        if item.get("category") != "dafyomi":
            continue
        day = datetime.date.fromisoformat(_text(item.get("date")))
        masechet, _, number = _text(item.get("title")).rpartition(" ")
        daf = int(number)
        hebrew = _text(item.get("hebrew")).split(_DAF)[0]
        last = runs[-1] if runs else None
        if (
            last is not None
            and last.masechet == masechet
            and last.last + 1 == daf
            and last.end + datetime.timedelta(days=1) == day
        ):
            runs[-1] = last.model_copy(update={"last": daf})
        else:
            runs.append(
                daf_yomi.Run(
                    start=day, masechet=masechet, hebrew=hebrew, first=daf, last=daf
                )
            )
    return runs


def dump(data: daf_yomi.DafYomiFile) -> str:
    """The file, one run a line (small, and readable in a diff)."""
    plain = data.model_dump(mode="json")

    def line(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    head = ",\n".join(
        f" {line(k)}:{line(plain[k])}" for k in ("source", "first", "last")
    )
    runs = ",\n".join(f"  {line(r)}" for r in plain["runs"])
    return "{\n" + head + ',\n "runs":[\n' + runs + "\n ]\n}\n"


class Command(BaseCommand):
    help = (
        "Write the Daf Yomi cycle to tssite/schedules/data/daf_yomi.json, from "
        "Hebcal (CC BY 4.0). Run it, and commit the file, when the tests say it is "
        "running out. It is the only thing that calls Hebcal for Daf Yomi; the site "
        "reads the file."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--first-year", type=int, default=daf_yomi.FIRST_YEAR)
        parser.add_argument("--last-year", type=int, default=daf_yomi.LAST_YEAR)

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
        items: list[hebcal.JsonObject] = []
        for start, end in hebcal.windows(first, last):
            found = source.get_json(hebcal.daf_yomi_url(start, end)).get("items")
            if isinstance(found, list):
                items += [i for i in found if isinstance(i, dict)]
        data = daf_yomi.DafYomiFile(
            source=daf_yomi.CREDIT, first=first, last=last, runs=runs_from(items)
        )
        with open(daf_yomi.DAF_YOMI_FILE, "w", encoding="utf-8") as f:
            f.write(dump(data))
        self.stdout.write(
            f"{len(data.runs)} runs of dapim, {first_year} to {last_year}"
        )
