from django.http import HttpRequest, JsonResponse

from tssite.catalog.api import (
    LISTING_ORDERING,
    lessons,
    talmud_lessons,
    talmud_recordings,
    with_nodes,
    without_placeholders,
)
from tssite.media.api import Recording


def _blank_to_none[T](value: T | str | None) -> T | str | None:
    """The API leaves out a field that is None or an empty string."""
    return value if value != "" else None


def all(request: HttpRequest) -> JsonResponse:
    values: list[dict[str, object]] = []

    # (the Talmud is listed after the rest, below)
    records = without_placeholders(
        with_nodes(Recording.objects.all()).exclude(
            part__unit__book__group__corpus__key="talmud"
        )
    ).order_by(*LISTING_ORDERING)
    for c in lessons(records, teamim=True):
        teamim: list[dict[str, object]] = []
        for t in c.teamim:
            this_reader = t.reader
            if this_reader is None:
                raise ValueError(f"teamim {t.id} has no reader")
            teamim.append(
                {
                    "reader_title": _blank_to_none(this_reader.title),
                    "reader_fname": _blank_to_none(this_reader.fname),
                    "reader_mname": _blank_to_none(this_reader.mname),
                    "reader_lname": _blank_to_none(this_reader.lname),
                    "audio_url": t.audio.url,
                }
            )
        this_teacher = c.teacher
        if this_teacher is None:
            raise ValueError(f"class {c.id} has no teacher")
        values.append(
            {
                "division": _blank_to_none(c.division),
                "division_name": _blank_to_none(c.division_name),
                "division_title": _blank_to_none(c.division_title),
                "division_sponsor": _blank_to_none(c.division_sponsor),
                "division_sequence": _blank_to_none(c.division_sequence),
                "segment": _blank_to_none(c.segment),
                "segment_name": _blank_to_none(c.segment_name),
                "segment_title": _blank_to_none(c.segment_title),
                "segment_sponsor": _blank_to_none(c.segment_sponsor),
                "segment_sequence": _blank_to_none(c.segment_sequence),
                "section": _blank_to_none(c.section),
                "section_name": _blank_to_none(c.section_name),
                "section_title": _blank_to_none(c.section_title),
                "section_sponsor": _blank_to_none(c.section_sponsor),
                "section_sequence": _blank_to_none(c.section_sequence),
                "unit": _blank_to_none(c.unit),
                "unit_name": _blank_to_none(c.unit_name),
                "unit_title": _blank_to_none(c.unit_title),
                "unit_sponsor": _blank_to_none(c.unit_sponsor),
                "unit_sequence": _blank_to_none(c.unit_sequence),
                "part": _blank_to_none(c.part),
                "part_name": _blank_to_none(c.part_name),
                "part_title": _blank_to_none(c.part_title),
                "part_sponsor": _blank_to_none(c.part_sponsor),
                "part_sequence": _blank_to_none(c.part_sequence),
                "series": _blank_to_none(c.series),
                "series_name": _blank_to_none(c.series_name),
                "series_title": _blank_to_none(c.series_title),
                "series_sponsor": _blank_to_none(c.series_sponsor),
                "series_sequence": _blank_to_none(c.series_sequence),
                "start_chapter": _blank_to_none(c.start_chapter),
                "start_verse": _blank_to_none(c.start_verse),
                "end_chapter": _blank_to_none(c.end_chapter),
                "end_verse": _blank_to_none(c.end_verse),
                "audio_url": _blank_to_none(c.audio_url),
                "audio": c.audio.url if c.audio else "",
                "teamim": teamim if teamim else None,
                "teacher_title": this_teacher.title,
                "teacher_fname": this_teacher.fname,
                "teacher_mname": this_teacher.mname,
                "teacher_lname": this_teacher.lname,
                "teacher_short_bio": this_teacher.short_bio,
                "teacher_long_bio": this_teacher.long_bio,
                "teacher_image_url": this_teacher.image_url,
                "date": c.date,
                "video_url": c.video_url,
            }
        )

    for study in talmud_lessons(talmud_recordings(include_tests=True)):
        this_teacher = study.teacher
        if this_teacher is None:
            raise ValueError(f"talmud study {study.id} has no teacher")
        values.append(
            {
                "division": "talmud",
                "division_name": None,
                "division_title": "Talmud",
                "division_sponsor": None,
                "division_sequence": 7,
                "segment": study.seder,
                "segment_name": "Seder",
                "segment_title": study.seder.title(),
                "segment_sponsor": None
                if not study.seder_sponsor
                else study.seder_sponsor,
                "segment_sequence": None
                if not study.seder_sequence
                else study.seder_sequence,
                "section": study.masechet,
                "section_name": "Masechet",
                "section_title": study.masechet.title(),
                "section_sponsor": None
                if not study.masechet_sponsor
                else study.masechet_sponsor,
                "section_sequence": None
                if not study.masechet_sequence
                else study.masechet_sequence,
                "unit": study.daf,
                "unit_name": "Daf",
                "unit_title": study.daf,
                "unit_sponsor": None if not study.daf_sponsor else study.daf_sponsor,
                "unit_sequence": study.daf,
                "part": "",
                "part_name": "",
                "part_title": "",
                "part_sponsor": "",
                "part_sequence": "",
                "series": "first",
                "series_name": "",
                "series_title": "",
                "series_sponsor": "",
                "series_sequence": "",
                "audio": study.audio.url if study.audio else "",
                "teamim": "",
                "teacher_title": this_teacher.title,
                "teacher_fname": this_teacher.fname,
                "teacher_mname": this_teacher.mname,
                "teacher_lname": this_teacher.lname,
                "teacher_short_bio": this_teacher.short_bio,
                "teacher_long_bio": this_teacher.long_bio,
                "teacher_image_url": this_teacher.image_url,
                "date": study.date,
            }
        )
    values = [{k: v for k, v in obj.items() if v is not None} for obj in values]
    return JsonResponse(values, safe=False)
