"""Helpers for tests: build a recording and the nodes above it in one call."""

import datetime

from tssite.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    Recording,
    Series,
    Teacher,
    Unit,
)

# The corpus numbers the schedules and feeds rely on (the old division_sequence).
CORPUS_SEQUENCE = {
    "torah": 1,
    "neviim_rishonim": 2,
    "neviim_aharonim": 3,
    "tere_assar": 4,
    "ketuvim": 5,
    "mishna": 6,
    "parasha": 7,
    "talmud": 7,
}


def make_recording(
    *,
    division: str = "neviim_rishonim",
    segment: str = "",
    section: str = "yehoshua",
    section_title: str | None = "Yehoshua",
    unit: str = "1",
    unit_title: str | None = None,
    part: str = "",
    series: str = "first",
    teacher: Teacher | None = None,
    date: datetime.datetime | None = None,
    audio: str | None = None,
) -> Recording:
    corpus, _ = Corpus.objects.get_or_create(
        key=division, defaults={"sequence": CORPUS_SEQUENCE.get(division)}
    )
    group, _ = BookGroup.objects.get_or_create(corpus=corpus, slug=segment)
    book, _ = Book.objects.get_or_create(
        group=group, slug=section, defaults={"title": section_title}
    )
    unit_row, _ = Unit.objects.get_or_create(
        book=book,
        slug=unit,
        defaults={
            "title": unit_title,
            "sequence": int(unit) if unit.isdigit() else None,
        },
    )
    part_row, _ = Part.objects.get_or_create(unit=unit_row, slug=part)
    series_row, _ = Series.objects.get_or_create(corpus=corpus, slug=series)
    return Recording.objects.create(
        part=part_row, series=series_row, teacher=teacher, date=date, audio=audio
    )
