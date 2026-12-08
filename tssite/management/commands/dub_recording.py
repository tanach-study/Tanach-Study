"""Make a draft AI dub of one recording in the teacher's own voice (spec 79).

    uv run python manage.py dub_recording 1234 --language es

Refuses unless DUBBING_ENABLED is on (D-22, D-18), the language is in
DUB_LANGUAGES and the teacher has signed consent for it. The dub is a draft:
nobody hears it until it is reviewed and published in the admin (Dubs).
"""

import urllib3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media.api import (
    DubError,
    DubProvider,
    Recording,
    default_dub_provider,
    dub_recording,
)


def provider() -> DubProvider:
    return default_dub_provider()


def fetch_audio(recording: Recording) -> bytes:
    """The class's audio from the CDN (the only download this command makes)."""
    url = recording.audio.url if recording.audio else (recording.audio_url or "")
    if not url:
        raise CommandError("The recording has no audio.")
    if url.startswith("//"):
        url = f"https:{url}"
    response = urllib3.request("GET", url, timeout=urllib3.Timeout(connect=5, read=120))
    if response.status != 200:
        raise CommandError(f"Could not download the audio: HTTP {response.status}")
    return bytes(response.data)


class Command(BaseCommand):
    help = "Make a draft AI dub of a recording (needs the teacher's consent)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("recording_id", type=int)
        parser.add_argument("--language", default="es", help="es (default) or he")

    def handle(self, *args: object, **options: object) -> None:
        if not settings.DUBBING_ENABLED:
            raise CommandError("Dubbing is off (DUBBING_ENABLED; D-22, D-18).")
        recording = (
            Recording.objects.select_related("teacher")
            .filter(pk=int(str(options["recording_id"])))
            .first()
        )
        if recording is None:
            raise CommandError("No such recording.")
        try:
            dub = dub_recording(
                recording, str(options["language"]), provider(), fetch_audio
            )
        except DubError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            f"Draft dub {dub.pk} ({dub.language}) made by {dub.provider}. "
            "Review and publish it in the admin under Dubs."
        )
