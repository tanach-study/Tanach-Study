"""Parasha Study Plus: one sefer of one study track."""

from django.http import Http404, HttpRequest, HttpResponse

from tssite.catalog.api import parasha_plus
from tssite.core.files import file_url
from tssite.people.api import player_name

from .common import render_page

PROGRAM = "parashastudyplus"


def sefer(request: HttpRequest, track: str, sefer: str) -> HttpResponse:
    records = parasha_plus.plus_records(track, sefer)
    if not records:
        raise Http404
    base = records[0]

    items = []
    for i, record in enumerate(records):
        teacher = record.teacher
        names = (
            (teacher.title, teacher.fname, teacher.mname, teacher.lname)
            if teacher
            else ("", "", None, "")
        )
        title = record.unit_title or ""
        label = f"Parashat {title}"
        if record.series_title:
            label = f"{label}: {record.series_title} Round"
        # A recording with a video gets the Audio / Video player, the others
        # just the audio player
        has_video = bool(record.video_url)
        items.append(
            {
                "index": i,
                "selected": i == 0,
                "hidden": i != 0,
                "label": label,
                "has_video": has_video,
                # (the audio-only player shows "Now Playing: <name> <part>" with
                # an empty part, so its name is followed by a space)
                "now_playing": title if has_video else f"{title} ",
                "title": f"Parashat {title}",
                "image": teacher.image_url if teacher else None,
                "teacher": player_name(*names),
                "bio": teacher.short_bio if teacher else "",
                "audio": file_url(record.audio),
                "recording_id": record.id,
                "video": record.video_url,
                "tabs": None,
            }
        )

    track_name = base.segment_title or base.segment
    sefer_name = f"{base.section_name or 'Sefer'} {base.section_title or sefer}"
    return render_page(
        request,
        "web/parasha_plus/sefer.html",
        {
            "page_title": f"{track_name}: {sefer_name}",
            "sponsor": base.segment_sponsor,
            "items": items,
        },
        program=PROGRAM,
    )
