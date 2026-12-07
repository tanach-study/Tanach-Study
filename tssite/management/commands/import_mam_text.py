import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.library.api import BOOKS, DATA_DIR, BookInfo, mam, sefaria_book, texts

BUCKET = "https://storage.googleapis.com/sefaria-export/json/Tanakh"
VERSION = "Miqra according to the Masorah"
CATEGORY = {"torah": "Torah", "ketuvim": "Writings"}


def source_url(book: BookInfo) -> str:
    title = (sefaria_book(book.key) or "").replace("_", " ")
    category = CATEGORY.get(book.file, "Prophets")
    parts = (category, urllib.parse.unquote(title), "Hebrew", f"{VERSION}.json")
    return f"{BUCKET}/" + "/".join(urllib.parse.quote(p) for p in parts)


def consonants(text: str) -> str:
    return re.sub(r"[^\u05d0-\u05ea]", "", text)


def written_as_read(text: str) -> str:
    """data/tanach writes a ketiv/qere as `ketiv [qere]`: keep the qere."""
    return re.sub(r"\S+ \[([^\]]+)\]", r"\1", text)


def fetch(book: BookInfo) -> list[list[str]]:
    try:
        with urllib.request.urlopen(source_url(book), timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        message = f"could not get {book.key}: {error}"
        raise CommandError(message) from error
    return [list(chapter) for chapter in data["text"]]


class Command(BaseCommand):
    help = (
        "Build tssite/library/data/tanach_teamim/*.json: the Hebrew text with "
        "טעמים and paragraph marks from Sefaria's 'Miqra according to the "
        "Masorah' (CC BY-SA 4.0), downloaded from Sefaria's public export. "
        "The verse counts of every perek are checked against data/tanach; a "
        "difference is listed and the command fails (nothing is written)."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--out", type=Path, default=DATA_DIR / "tanach_teamim")
        parser.add_argument(
            "--source",
            type=Path,
            help="a folder of the downloaded files (<slug>.json) instead of the network",
        )

    def handle(
        self, *args: object, out: Path, source: Path | None, **options: object
    ) -> None:
        written: dict[str, dict[str, object]] = {}
        problems: list[str] = []
        perakim = 0
        verses_total = 0
        spelled_differently = 0
        for book in BOOKS:
            if source:
                raw = json.loads((source / f"{book.key}.json").read_text("utf-8"))[
                    "text"
                ]
            else:
                raw = fetch(book)
            ours = texts.load_text_file("tanach", book.file)[book.key].hebrew
            if len(raw) != len(ours):
                problems.append(f"{book.key}: {len(raw)} perakim, ours {len(ours)}")
                continue
            hebrew: list[list[str]] = []
            marks: list[list[str]] = []
            pairs: dict[str, list[list[str]]] = {}
            inner: dict[str, list[list[object]]] = {}
            for c, chapter in enumerate(raw):
                if len(chapter) != len(ours[c]):
                    problems.append(
                        f"{book.key} {c + 1}: {len(chapter)} verses, ours {len(ours[c])}"
                    )
                verses = [mam.clean_verse(v) for v in chapter]
                hebrew.append([v.text for v in verses])
                marks.append([v.mark for v in verses])
                for i, verse in enumerate(verses):
                    verses_total += 1
                    if consonants(written_as_read(ours[c][i])) != consonants(
                        verse.text
                    ):
                        spelled_differently += 1
                    if verse.ketiv_qere:
                        pairs[f"{c + 1}:{i + 1}"] = [list(p) for p in verse.ketiv_qere]
                    if verse.inner:
                        inner[f"{c + 1}:{i + 1}"] = [list(m) for m in verse.inner]
                perakim += 1
            written.setdefault(book.file, {})[book.key] = {
                "hebrew": hebrew,
                "marks": marks,
                "ketiv_qere": pairs,
                "inner_marks": inner,
            }
        if problems:
            for line in problems:
                self.stderr.write(line)
            message = f"{len(problems)} verse-count differences; nothing written"
            raise CommandError(message)
        out.mkdir(parents=True, exist_ok=True)
        for name, books in written.items():
            (out / f"{name}.json").write_text(
                json.dumps(books, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
        self.stdout.write(f"{perakim} perakim written to {out}")
        self.stdout.write(
            f"{spelled_differently} of {verses_total} verses are spelled or read "
            "differently from data/tanach (two editions; the new text is MAM)"
        )
