"""Fill the local database from the site's /all JSON, for comparing pages.

Run from server/ with CI=true so Django uses SQLite:

    export CI=true SECRET_KEY=dev
    python manage.py migrate
    python tools/parity/load_fixture.py --url https://lachish.tanachstudy.com/all

or from a saved copy:  --file all.json.  Existing classes, teachers, teamim and
Talmud rows are deleted first (use --keep to skip that).

/all is a flattened view of the Class and TalmudStudy tables, so this rebuilds
the rows from it: teachers are matched by name, audio paths become the stored
file names, and sponsor text becomes plain strings (Talmud sponsors become
TalmudSponsor rows).
"""

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path
from urllib.parse import unquote

SERVER_DIR = Path(__file__).resolve().parents[2]

CLASS_FIELDS = [
    f"{level}_{suffix}"
    for level in ("division", "segment", "section", "unit", "part", "series")
    for suffix in ("name", "title", "sponsor", "sequence")
] + ["division", "segment", "section", "unit", "part", "series"]
OTHER_CLASS_FIELDS = ["start_chapter", "start_verse", "end_chapter", "end_verse"]


def load_rows(args):
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            return json.load(f)
    request = urllib.request.Request(args.url, headers={"User-Agent": "parity-tools"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def stored_name(url):
    """The file name Django stores for an upload served at url (/archives/x.mp3)."""
    return unquote(url).lstrip("/") if url else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--url", default="https://lachish.tanachstudy.com/all")
    source.add_argument("--file", help="a saved copy of /all")
    parser.add_argument(
        "--keep", action="store_true", help="do not delete existing rows first"
    )
    args = parser.parse_args()

    sys.path.insert(0, str(SERVER_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tsAdmin.settings")
    os.environ.setdefault("SECRET_KEY", "dev")
    import django

    django.setup()
    from django.db import transaction
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    from tssite.models import (
        Class,
        TalmudSponsor,
        TalmudStudy,
        Teacher,
        Teamim,
    )

    rows = load_rows(args)
    teachers = {}

    def teacher_for(row, prefix="teacher_"):
        names = tuple(
            row.get(prefix + key) for key in ("title", "fname", "mname", "lname")
        )
        if not any(names):
            return None
        if names in teachers:
            teacher = teachers[names]
            # A person first seen as a teamim reader has no bio; fill it in
            # when they turn up as a teacher
            bio = {
                "short_bio": (row.get(prefix + "short_bio") or "")[:256],
                "long_bio": row.get(prefix + "long_bio") or "",
                "image_url": row.get(prefix + "image_url"),
            }
            changed = [f for f, v in bio.items() if v and not getattr(teacher, f)]
            for field in changed:
                setattr(teacher, field, bio[field])
            if changed:
                teacher.save(update_fields=changed)
        else:
            title, fname, mname, lname = names
            teachers[names] = Teacher.objects.create(
                title=title or "",
                fname=fname or "",
                mname=mname,
                lname=lname or "",
                short_bio=(row.get(prefix + "short_bio") or "")[:256],
                long_bio=row.get(prefix + "long_bio") or "",
                image_url=row.get(prefix + "image_url"),
            )
        return teachers[names]

    def sponsor_for(text):
        if not text:
            return None
        return TalmudSponsor.objects.create(line_one=text)

    with transaction.atomic():
        if not args.keep:
            for model in (Teamim, Class, TalmudStudy, TalmudSponsor, Teacher):
                model.objects.all().delete()

        counts = {"class": 0, "talmud": 0, "teamim": 0}
        for row in rows:
            teacher = teacher_for(row)
            date = parse_datetime(row["date"]) if row.get("date") else None
            if row.get("division") == "talmud":
                TalmudStudy.objects.create(
                    seder=row["segment"],
                    seder_sponsor=sponsor_for(row.get("segment_sponsor")),
                    seder_sequence=row.get("segment_sequence") or None,
                    masechet=row["section"],
                    masechet_sponsor=sponsor_for(row.get("section_sponsor")),
                    masechet_sequence=row.get("section_sequence") or None,
                    daf=int(row["unit"]),
                    daf_sponsor=sponsor_for(row.get("unit_sponsor")),
                    audio=stored_name(row.get("audio")),
                    teacher=teacher,
                    date=date or timezone.now(),
                )
                counts["talmud"] += 1
                continue

            values = {
                field: row[field]
                for field in CLASS_FIELDS + OTHER_CLASS_FIELDS
                if row.get(field) not in (None, "")
            }
            for required in ("division", "section", "unit"):
                values[required] = str(row.get(required) or "")
            for sequence in [f for f in CLASS_FIELDS if f.endswith("_sequence")]:
                if sequence in values:
                    values[sequence] = int(values[sequence])
            cls = Class.objects.create(
                audio=stored_name(row.get("audio")),
                audio_url=row.get("audio_url"),
                video_url=row.get("video_url"),
                teacher=teacher,
                date=date,
                **values,
            )
            counts["class"] += 1
            for item in row.get("teamim") or []:
                reader = teacher_for(item, prefix="reader_")
                Teamim.objects.create(
                    post=cls, reader=reader, audio=stored_name(item.get("audio_url"))
                )
                counts["teamim"] += 1

    print(
        f"Loaded {counts['class']} classes, {counts['talmud']} Talmud classes, "
        f"{counts['teamim']} teamim recordings and {len(teachers)} teachers."
    )


if __name__ == "__main__":
    main()
