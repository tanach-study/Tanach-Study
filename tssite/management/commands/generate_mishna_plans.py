import datetime
import json

from django.core.management.base import BaseCommand, CommandParser

from tssite.catalog.api import mishna
from tssite.schedules import hebcal, mishna_plan


def _line(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Command(BaseCommand):
    help = (
        "Write tssite/schedules/data/mishna_plans.json (Mishna in a year: the daily "
        "number of each Hebrew year) and, with --yomit, mishna_yomit.json from "
        "Hebcal (CC BY 4.0). A year's plan, once published, is kept as it is: "
        "only years not in the file are added unless --recompute."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--first-year", type=int, default=mishna_plan.FIRST_YEAR)
        parser.add_argument("--last-year", type=int, default=mishna_plan.LAST_YEAR)
        parser.add_argument("--recompute", action="store_true")
        parser.add_argument(
            "--yomit", action="store_true", help="also fetch Mishna Yomit"
        )

    def handle(
        self,
        *args: object,
        first_year: int,
        last_year: int,
        recompute: bool,
        yomit: bool,
        **options: object,
    ) -> None:
        total = mishna.mishna_total()
        years: dict[str, mishna_plan.YearPlan] = {}
        if mishna_plan.PLANS_FILE.exists() and not recompute:
            years = dict(mishna_plan.plans_file().years)
        for year in range(first_year, last_year + 1):
            if str(year) not in years:
                years[str(year)] = mishna_plan.compute_plan(year, total)
        plans = mishna_plan.PlansFile(total=total, years=dict(sorted(years.items())))
        body = ",\n".join(
            f"  {_line(k)}:{_line(v.model_dump(mode='json'))}"
            for k, v in plans.years.items()
        )
        mishna_plan.PLANS_FILE.write_text(
            '{\n "total":' + str(total) + ',\n "years":{\n' + body + "\n }\n}\n",
            encoding="utf-8",
        )
        self.stdout.write(f"{len(years)} year plans ({total} mishnayot)")
        if yomit:
            self._yomit(first_year, last_year)

    def _yomit(self, first_year: int, last_year: int) -> None:
        source = hebcal.default_fetcher()
        first = mishna_plan.rosh_hashana(first_year)
        last = mishna_plan.rosh_hashana(last_year + 1) - datetime.timedelta(days=1)
        days: dict[str, mishna_plan.YomitDay] = {}
        unknown: set[str] = set()
        for start, end in hebcal.windows(first, last, days=365):
            answer = source.get_json(hebcal.myomi_url(start, end))
            items = answer.get("items")
            for item in items if isinstance(items, list) else []:
                if not isinstance(item, dict) or item.get("category") != "mishnayomi":
                    continue
                title, date = item.get("title"), item.get("date")
                if not isinstance(title, str) or not isinstance(date, str):
                    continue
                parsed = mishna_plan.parse_hebcal_range(title)
                if parsed is None:
                    unknown.add(title)
                    continue
                days[date[:10]] = mishna_plan.YomitDay(
                    title=title, first=parsed[0], last=parsed[1]
                )
        if unknown:
            self.stderr.write(f"could not read: {sorted(unknown)[:10]}")
        body = ",\n".join(
            f"  {_line(d)}:{_line(v.model_dump(mode='json'))}"
            for d, v in sorted(days.items())
        )
        mishna_plan.YOMIT_FILE.write_text(
            "{\n"
            f' "source":{_line("Mishna Yomit: Hebcal.com (CC BY 4.0)")},\n'
            f' "first":{_line(first.isoformat())},\n'
            f' "last":{_line(last.isoformat())},\n'
            ' "days":{\n' + body + "\n }\n}\n",
            encoding="utf-8",
        )
        self.stdout.write(f"{len(days)} days of Mishna Yomit")
