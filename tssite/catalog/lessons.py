"""What the pages and feeds read: a recording with the whole path to it spelled out.

A `Lesson` carries the names the old `Class` row did (division, segment, section,
unit, part, series, each with name, title, sponsor and sequence), built from a
`Recording` and the nodes above it, so the views and templates keep reading the
same attributes. Text the old rows left empty or null is kept as stored, because
the pages and feeds print the two differently.

`TalmudLesson` is the same for a recording of the Talmud (a seder, a masechet and
a daf), which the old data kept in its own model.
"""

import datetime
from dataclasses import dataclass

from django.db.models.fields.files import FieldFile

from tssite.core.files import playable_url
from tssite.media.api import AudioState, Recording, TeamimReading, audio_state
from tssite.people.api import Teacher


@dataclass(frozen=True)
class TeamimItem:
    """A reader's reading of the text of a lesson, with the cantillation marks."""

    id: int
    reader: Teacher | None
    audio: FieldFile
    media_status: str = "unchecked"

    @property
    def audio_src(self) -> str:
        return playable_url(self.audio)

    @property
    def audio_state(self) -> AudioState:
        return audio_state(self.audio_src, self.media_status)


@dataclass(frozen=True)
class Lesson:
    id: int
    division: str
    division_name: str | None
    division_title: str | None
    division_sponsor: str | None
    division_sequence: int | None
    segment: str | None
    segment_name: str | None
    segment_title: str | None
    segment_sponsor: str | None
    segment_sequence: int | None
    section: str
    section_name: str | None
    section_title: str | None
    section_sponsor: str | None
    section_sequence: int | None
    unit: str
    unit_name: str | None
    unit_title: str | None
    unit_sponsor: str | None
    unit_sequence: int | None
    part: str | None
    part_name: str | None
    part_title: str | None
    part_sponsor: str | None
    part_sequence: int | None
    series: str | None
    series_name: str | None
    series_title: str | None
    series_sponsor: str | None
    series_sequence: int | None
    start_chapter: str | None
    start_verse: str | None
    end_chapter: str | None
    end_verse: str | None
    audio: FieldFile
    audio_url: str | None
    video_url: str | None
    date: datetime.datetime | None
    teacher: Teacher | None
    teamim: tuple[TeamimItem, ...] = ()
    media_status: str = "unchecked"
    audio_bytes: int | None = None
    # What the class is about (spec 30): a sentence or two, and short tags
    description: str = ""
    topics: tuple[str, ...] = ()
    duration_seconds: int | None = None

    @property
    def audio_src(self) -> str:
        """The address of the audio, or "" if nothing was recorded."""
        return playable_url(self.audio, self.audio_url)

    @property
    def audio_state(self) -> AudioState:
        """ "ready", "missing" (not yet recorded) or "restoring" (file gone)."""
        return audio_state(self.audio_src, self.media_status)

    def get_location(self) -> str:
        toreturn = ""

        if self.division == "torah":
            toreturn = (
                f"/parasha-study/perakim/{self.section}/{self.unit}?part={self.part}"
            )
        elif self.division in (
            "neviim_rishonim",
            "neviim_aharonim",
            "tere_assar",
            "ketuvim",
        ):
            if self.part:
                toreturn = (
                    f"/tanach-study/perakim/{self.section}/{self.unit}?part={self.part}"
                )
            else:
                toreturn = f"/tanach-study/perakim/{self.section}/{self.unit}"

        elif self.division == "parasha":
            toreturn = f"/parasha-plus-study/sefarim/{self.segment}/{self.section}?part={self.unit}"

        elif self.division == "mishna":
            toreturn = f"/mishna-study/perek/{self.segment}/{self.section}/{self.unit}?part={self.part}"
        return toreturn

    def __str__(self) -> str:
        toreturn = ""

        if self.division == "torah":
            toreturn = f"Torah - Sefer {self.section_title} Parashat {self.unit_title}: Part {self.part}"
        elif self.division in (
            "neviim_rishonim",
            "neviim_aharonim",
            "tere_assar",
            "ketuvim",
        ):
            if self.part:
                toreturn = f"Tanach - Sefer {self.section_title}: Perek {self.unit.title()} Part {self.part}"
            else:
                toreturn = (
                    f"Tanach - Sefer {self.section_title}: Perek {self.unit.title()}"
                )

        elif self.division == "parasha":
            if self.series is not None:
                toreturn = f"{self.division.title()} - {self.segment_title}: {self.section_title} {self.unit.title()} ({self.series.title()})"
            else:
                toreturn = f"{self.division.title()} - {self.segment_title}: {self.section_title} {self.unit.title()}"

        elif self.division == "mishna":
            toreturn = f"{self.division_title} - {self.segment_title}: {self.section_title} Perek {self.unit.title()} Mishna {self.part}"
        return toreturn


@dataclass(frozen=True)
class TalmudLesson:
    id: int
    seder: str
    seder_sponsor: str | None
    seder_sequence: int | None
    masechet: str
    masechet_sponsor: str | None
    masechet_sequence: int | None
    daf: int
    daf_sponsor: str | None
    audio: FieldFile
    teacher: Teacher | None
    date: datetime.datetime | None
    # An imported recording (R. Joseph Salem's archive) plays from audio_url
    audio_url: str | None = None
    series: str = ""
    media_status: str = "unchecked"
    audio_bytes: int | None = None
    description: str = ""

    @property
    def audio_src(self) -> str:
        return playable_url(self.audio, self.audio_url)

    @property
    def audio_state(self) -> AudioState:
        return audio_state(self.audio_src, self.media_status)

    def __str__(self) -> str:
        return f"Masechet {self.masechet.title()} Daf {self.daf} with {self.teacher}"

    def get_location(self) -> str:
        teacher = str(self.teacher).lower().replace(".", "").replace(" ", "-")
        return f"/talmud-study/dapim/{self.seder}/{self.masechet}/{self.daf}?{teacher}"


def _none_if_empty(value: str) -> str | None:
    """A slug the old rows left out reads as None."""
    return value or None


def teamim_items(recording: Recording) -> tuple[TeamimItem, ...]:
    """The readings of a recording (fetch them with `prefetch_related` first)."""
    readings: list[TeamimReading] = list(recording.teamim_readings.all())
    return tuple(
        TeamimItem(
            id=r.pk,
            reader=r.reader,
            audio=r.audio,
            media_status=r.media_status,
        )
        for r in sorted(readings, key=lambda r: r.pk)
    )


def lesson_of(recording: Recording, teamim: bool = False) -> Lesson:
    """A recording of Tanach, Mishna or Parasha Plus as the pages read it."""
    part = recording.part
    unit = part.unit
    book = unit.book
    group = book.group
    corpus = group.corpus
    series = recording.series
    return Lesson(
        id=recording.pk,
        division=corpus.key,
        division_name=corpus.name,
        division_title=corpus.title,
        division_sponsor=corpus.sponsor.text if corpus.sponsor else None,
        division_sequence=corpus.sequence,
        segment=_none_if_empty(group.slug),
        segment_name=group.name,
        segment_title=group.title,
        segment_sponsor=group.sponsor.text if group.sponsor else None,
        segment_sequence=group.sequence,
        section=book.slug,
        section_name=book.name,
        section_title=book.title,
        section_sponsor=book.sponsor.text if book.sponsor else None,
        section_sequence=book.sequence,
        unit=unit.slug,
        unit_name=unit.name,
        unit_title=unit.title,
        unit_sponsor=unit.sponsor.text if unit.sponsor else None,
        unit_sequence=unit.sequence,
        part=_none_if_empty(part.slug),
        part_name=part.name,
        part_title=part.title,
        part_sponsor=part.sponsor.text if part.sponsor else None,
        part_sequence=part.sequence,
        series=_none_if_empty(series.slug),
        series_name=series.name,
        series_title=series.title,
        series_sponsor=series.sponsor.text if series.sponsor else None,
        series_sequence=series.sequence,
        start_chapter=part.start_chapter,
        start_verse=part.start_verse,
        end_chapter=part.end_chapter,
        end_verse=part.end_verse,
        audio=recording.audio,
        audio_url=recording.audio_url,
        video_url=recording.video_url,
        date=recording.date,
        teacher=recording.teacher,
        teamim=teamim_items(recording) if teamim else (),
        media_status=recording.media_status,
        audio_bytes=recording.audio_bytes,
        description=recording.description,
        topics=tuple(str(topic) for topic in recording.topics),
        duration_seconds=recording.duration_seconds,
    )


def talmud_lesson_of(recording: Recording) -> TalmudLesson:
    """A recording of the Talmud as the pages read it."""
    part = recording.part
    unit = part.unit
    book = unit.book
    group = book.group
    return TalmudLesson(
        id=recording.pk,
        seder=group.slug,
        seder_sponsor=group.sponsor.text if group.sponsor else None,
        seder_sequence=group.sequence,
        masechet=book.slug,
        masechet_sponsor=book.sponsor.text if book.sponsor else None,
        masechet_sequence=book.sequence,
        daf=int(unit.slug),
        daf_sponsor=unit.sponsor.text if unit.sponsor else None,
        audio=recording.audio,
        teacher=recording.teacher,
        date=recording.date,
        audio_url=recording.audio_url,
        series=recording.series.slug,
        media_status=recording.media_status,
        audio_bytes=recording.audio_bytes,
        description=recording.description,
    )
