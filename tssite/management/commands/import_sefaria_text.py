import datetime
import json
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.library.api import sefaria

INDEX_URL = (
    "https://raw.githubusercontent.com/Sefaria/Sefaria-Export/{commit}/books.json"
)
REPOSITORY = "https://github.com/Sefaria/Sefaria-Export"


def _text(raw: object) -> list[list[str]]:
    if not isinstance(raw, list) or not all(isinstance(c, list) for c in raw):
        raise CommandError("A Sefaria file did not hold chapters of verses")
    return [[str(verse) for verse in chapter] for chapter in raw]


class Command(BaseCommand):
    help = (
        "Copy the Tanakh text from Sefaria's public export into "
        "tssite/library/data/tanach/: the Hebrew with nikud and te'amim (Miqra "
        "according to the Masorah) and the English (JPS 1917), cleaned of markup, "
        "plus sources.json (versions, licences, addresses). Run it by hand on a "
        "developer's machine and commit the result; the app never fetches from Sefaria."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--commit",
            required=True,
            help="The commit of Sefaria-Export whose books.json lists the files (recorded in sources.json)",
        )
        parser.add_argument(
            "--index",
            help="A local books.json from that commit (default: download it)",
        )
        parser.add_argument(
            "--cache",
            default=".sefaria-cache",
            help="Folder for the downloaded files, reused when you run again",
        )

    def handle(
        self,
        *args: object,
        commit: str,
        index: str | None,
        cache: str,
        **options: object,
    ) -> None:
        if index:
            index_bytes = Path(index).read_bytes()
        else:
            index_bytes = self._download(INDEX_URL.format(commit=commit))
        listing = json.loads(index_bytes)
        entries = {
            (e["title"], e["language"], e["versionTitle"]): e
            for e in listing["books"]
            if e["categories"][:1] == ["Tanakh"]
        }
        cache_dir = Path(cache)
        cache_dir.mkdir(parents=True, exist_ok=True)

        files: dict[str, object] = {}
        for division, books in sefaria.BOOKS.items():
            texts: dict[str, dict[str, list[list[str]]]] = {}
            sources: dict[str, dict[str, object]] = {
                "hebrew": {"books": {}},
                "english": {"books": {}},
            }
            meta: dict[str, dict[str, str]] = {}
            for slug, title in books.items():
                texts[slug] = {}
                for language, version, clean in (
                    ("hebrew", sefaria.HEBREW_VERSION, sefaria.clean_hebrew),
                    ("english", sefaria.ENGLISH_VERSION, sefaria.clean_english),
                ):
                    entry = entries.get(
                        (
                            title,
                            "Hebrew" if language == "hebrew" else "English",
                            version,
                        )
                    )
                    if entry is None:
                        raise CommandError(f"{title}: no {version} in the index")
                    data = json.loads(self._cached(cache_dir, language, title, entry))
                    texts[slug][language] = [
                        [clean(v) for v in c] for c in _text(data["text"])
                    ]
                    meta[language] = {
                        "version_title": data["versionTitle"],
                        "license": data["license"],
                        "version_source": data["versionSource"],
                    }
                    books_record = sources[language]["books"]
                    assert isinstance(books_record, dict)
                    books_record[slug] = {
                        "sefaria_title": title,
                        "export_url": entry["json_url"],
                    }
                hebrew, english = texts[slug]["hebrew"], texts[slug]["english"]
                if [len(c) for c in hebrew] != [len(c) for c in english]:
                    raise CommandError(f"{title}: Hebrew and English verses differ")
            for language in ("hebrew", "english"):
                sources[language].update(meta[language])
            out = sefaria.TANACH_DIR / f"{division}.json"
            out.write_text(
                json.dumps(texts, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            files[division] = sources
            self.stdout.write(f"{out.name}: {len(books)} books")

        record = {
            "export_repository": REPOSITORY,
            "export_commit": commit,
            "export_index_generated_at": listing["generated_at"],
            "imported_on": datetime.date.today().isoformat(),
            "files": files,
        }
        (sefaria.TANACH_DIR / "sources.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )

    def _cached(
        self, cache_dir: Path, language: str, title: str, entry: dict[str, str]
    ) -> bytes:
        path = cache_dir / f"{language}__{title}.json"
        if not path.exists():
            path.write_bytes(self._download(entry["json_url"]))
        return path.read_bytes()

    def _download(self, url: str) -> bytes:
        with urllib.request.urlopen(
            url, timeout=60
        ) as response:  # fixed https addresses from Sefaria's index
            data: bytes = response.read()
        return data
