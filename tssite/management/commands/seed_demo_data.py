"""Fill an empty development database with sample Nach recordings.

The public pages read the database, and the README says to load a dump to see
them. When there is no dump (a cloud session, a fresh clone), this gives every
Nevi'im and Ketuvim perek in tssite/library/data/ a sample recording by a
sample teacher, so the study pages, schedules and the learner pages can be
tried and screenshotted. It refuses to run unless DEBUG or CI is set, and it
never touches a database that already has recordings (unless --force).

    CI=true SECRET_KEY=dev DEBUG=1 HOST=localhost \
        uv run python manage.py seed_demo_data

The pages build audio URLs through the S3 storage, so run the server with
AWS_STORAGE_BUCKET_NAME=dev AWS_S3_CUSTOM_DOMAIN=cdn.tanachstudy.com (no AWS
access is needed or used; the sample paths may not exist on the CDN).
"""

import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from tssite.library.api import Book, BookGroup, Corpus, Part, Series, Unit, texts
from tssite.media.api import Recording, TeamimReading
from tssite.people.api import Teacher

# corpus key, its sequence (what the schedules and feeds order by), its title
# and the folder the sample audio paths use
CORPORA = (
    ("neviim_rishonim", 2, "Nevi'im Rishonim", "Neviim Rishonim"),
    ("neviim_aharonim", 3, "Nevi'im Aharonim", "Neviim Aharonim"),
    ("tere_assar", 4, "Tere Asar", "Trei Asar"),
    ("ketuvim", 5, "Ketuvim", "Ketuvim"),
)

TITLES = {
    "yehoshua": "Yehoshua",
    "shofetim": "Shofetim",
    "shemuel1": "Shemuel I",
    "shemuel2": "Shemuel II",
    "melachim1": "Melachim I",
    "melachim2": "Melachim II",
    "yeshayahu": "Yeshayahu",
    "yirmiyahu": "Yirmiyahu",
    "yehezkel": "Yehezkel",
    "hoshea": "Hoshea",
    "yoel": "Yoel",
    "amos": "Amos",
    "ovadia": "Ovadia",
    "yonah": "Yonah",
    "michah": "Michah",
    "nahum": "Nahum",
    "habakuk": "Habakuk",
    "sephania": "Sephania",
    "hagai": "Hagai",
    "zecharia": "Zecharia",
    "malachi": "Malachi",
    "divre-hayamim-1": "Divre HaYamim I",
    "divre-hayamim-2": "Divre HaYamim II",
    "tehillim": "Tehillim",
    "mishle": "Mishle",
    "iyov": "Iyov",
    "shir-hashirim": "Shir HaShirim",
    "ruth": "Ruth",
    "eichah": "Eichah",
    "kohelet": "Kohelet",
    "esther": "Esther",
    "daniel": "Daniel",
    "ezra": "Ezra",
    "nehemya": "Nehemya",
}

# Perakim left without a recording, so the text-only perek page can be seen
NO_RECORDING = {("ovadia", "1"), ("yoel", "4")}
# Perakim recorded in two parts, and perakim with a second series as well
TWO_PARTS = {("yehoshua", "2"), ("tehillim", "119")}
SECOND_SERIES = {("yehoshua", "1"), ("yehoshua", "3")}


class Command(BaseCommand):
    help = "Fill an empty development database with sample Nach recordings."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="add the sample rows even if there are recordings already",
        )

    def handle(self, *args: object, **options: object) -> None:
        if not (settings.DEBUG or os.getenv("CI")):
            raise CommandError("Only for development: set DEBUG=1 or CI=true.")
        if Recording.objects.exists() and not options["force"]:
            raise CommandError("The database has recordings already (see --force).")
        with transaction.atomic():
            created = self._seed()
        self.stdout.write(f"Created {created} sample recordings.")

    def _seed(self) -> int:
        teacher, _ = Teacher.objects.get_or_create(
            title="R.",
            fname="Sample",
            lname="Teacher",
            defaults={"short_bio": "A sample teacher (demo data).", "long_bio": ""},
        )
        second, _ = Teacher.objects.get_or_create(
            title="Mrs.",
            fname="Second",
            lname="Teacher",
            defaults={
                "short_bio": "A second sample voice (demo data).",
                "long_bio": "",
            },
        )
        reader, _ = Teacher.objects.get_or_create(
            title="Mr.",
            fname="Sample",
            lname="Reader",
            defaults={
                "short_bio": "Reads with the teamim (demo data).",
                "long_bio": "",
            },
        )
        created = 0
        for key, sequence, title, folder in CORPORA:
            corpus, _ = Corpus.objects.get_or_create(
                key=key, defaults={"sequence": sequence, "title": title}
            )
            group, _ = BookGroup.objects.get_or_create(corpus=corpus, slug="")
            first, _ = Series.objects.get_or_create(
                corpus=corpus, slug="first", defaults={"sequence": 1}
            )
            later, _ = Series.objects.get_or_create(
                corpus=corpus, slug="second", defaults={"sequence": 2}
            )
            for book_sequence, (slug, text) in enumerate(
                texts.load_text_file("tanach", key).items(), start=1
            ):
                book_title = TITLES.get(slug, slug.title())
                book, _ = Book.objects.get_or_create(
                    group=group,
                    slug=slug,
                    defaults={"title": book_title, "sequence": book_sequence},
                )
                for number in range(1, len(text.hebrew) + 1):
                    perek = str(number)
                    unit, _ = Unit.objects.get_or_create(
                        book=book,
                        slug=perek,
                        defaults={"sequence": number, "name": "Perek"},
                    )
                    if (slug, perek) in NO_RECORDING:
                        continue
                    part_slugs = ["a", "b"] if (slug, perek) in TWO_PARTS else [""]
                    for part_sequence, part_slug in enumerate(part_slugs, start=1):
                        part, _ = Part.objects.get_or_create(
                            unit=unit,
                            slug=part_slug,
                            defaults={"sequence": part_sequence},
                        )
                        path = (
                            f"archives/{folder}/{book_title}/"
                            f"{slug}-{perek}{part_slug}.mp3"
                        )
                        recording = Recording.objects.create(
                            part=part, series=first, teacher=teacher, audio=path
                        )
                        created += 1
                        if number <= 3:
                            TeamimReading.objects.create(
                                recording=recording,
                                reader=reader,
                                audio=path.replace(".mp3", "-teamim.mp3"),
                            )
                        if (slug, perek) in SECOND_SERIES:
                            Recording.objects.create(
                                part=part, series=later, teacher=second, audio=path
                            )
                            created += 1
        return created
