import json
import urllib.error
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.library.api import BOOKS, chapter_count, sefaria_book, topics_file


def fetch(path: str) -> object:
    request = urllib.request.Request(
        f"https://www.sefaria.org/api/{path}",
        headers={
            "User-Agent": "TanachStudy topics builder",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data: object = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        message = f"Sefaria did not answer for {path}: {error}"
        raise CommandError(message) from error
    # Sefaria answers some bad requests with 200 and {"error": "..."} (in Dec
    # 2026 the ref-topic-links route said "Invalid language"). Treating that as
    # "no topics" would write a topics.json with 0 perakim, so stop instead.
    if isinstance(data, dict) and "error" in data:
        raise CommandError(f"Sefaria refused {path}: {data['error']}")
    return data


class Command(BaseCommand):
    help = (
        "Build tssite/library/data/topics.json: the people (and, from --places, "
        "the places) that Sefaria's topics API links to each perek of Nach. "
        "Run it where Sefaria's API can be reached; the site never calls it."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--sefer", help="only this sefer (the library's slug)")
        parser.add_argument(
            "--places",
            type=Path,
            help="a file of topic slugs, one per line, to keep as places "
            "(Sefaria's topic data does not say which topics are places)",
        )
        parser.add_argument("--out", type=Path, default=topics_file.DATA_FILE)

    def handle(
        self,
        *args: object,
        sefer: str | None,
        places: Path | None,
        out: Path,
        **options: object,
    ) -> None:
        refs: list[tuple[str, str, str]] = []
        for book in BOOKS:
            name = sefaria_book(book.key)
            if book.scope == "torah" or name is None:
                continue
            if sefer and book.key != sefer:
                continue
            refs.extend(
                (book.key, str(n), f"{name.replace('_', ' ')} {n}")
                for n in range(1, chapter_count(book) + 1)
            )
        if not refs:
            raise CommandError(f"no such sefer of Nach: {sefer}")
        wanted = frozenset(
            line.strip()
            for line in (places.read_text("utf-8").splitlines() if places else [])
            if line.strip()
        )
        data = topics_file.build(refs, fetch, wanted)
        out.write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        self.stdout.write(f"{len(data['perakim'])} perakim with topics -> {out}")
