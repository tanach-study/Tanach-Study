import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media.api import (
    PLAYLISTS,
    ApiSource,
    ExportSource,
    MapReport,
    Video,
    VideoSource,
    http_fetch,
    link_known_recordings,
    map_videos,
    sync_videos,
)
from tssite.schedules.api import is_holiday_skip


def auto_confirm_allowed(today: datetime.date) -> bool:
    """Rule links are confirmed unless Jesse asked for no automatic publishing on
    Shabbat and chagim (D-31, VIDEOS_PAUSE_ON_SHABBAT) and today is one."""
    if not settings.VIDEOS_PAUSE_ON_SHABBAT:
        return True
    return today.weekday() != 5 and not is_holiday_skip(today)


class Command(BaseCommand):
    help = (
        "Read Tanach Study's YouTube channel into Video rows, then tie each to its "
        "perek, mishna, daf or parasha by the rules on its title. Adds and updates "
        "only; a video gone from the channel is marked not embeddable. Needs "
        "YOUTUBE_API_KEY, or --from-file with a yt-dlp export. Safe to run again."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--from-file", help="a yt-dlp JSON export instead of the API"
        )
        parser.add_argument("--no-map", action="store_true", help="only sync")
        parser.add_argument(
            "--playlists", action="store_true", help="list playlists not in the table"
        )

    def handle(
        self,
        *args: object,
        from_file: str | None,
        no_map: bool,
        playlists: bool,
        **options: object,
    ) -> None:
        source: VideoSource
        if from_file:
            source = ExportSource(Path(from_file))
        else:
            if not settings.YOUTUBE_API_KEY:
                raise CommandError(
                    "YOUTUBE_API_KEY is not set. Set it in the environment (never in"
                    " the repo), or read a yt-dlp export with --from-file."
                )
            source = ApiSource(
                settings.YOUTUBE_API_KEY, settings.YOUTUBE_CHANNEL_ID, http_fetch
            )
        report = sync_videos(source)
        self.stdout.write(report.line())
        if playlists and isinstance(source, ApiSource):
            known = {playlist.playlist_id for playlist in PLAYLISTS}
            for found in source.playlists:
                if found.playlist_id not in known:
                    self.stdout.write(
                        f"not in playlists.py: {found.playlist_id} {found.title}"
                    )
        if no_map:
            return
        today = datetime.date.today()
        allowed = auto_confirm_allowed(today)
        if not allowed:
            self.stdout.write(
                "Shabbat or yom tov: links are suggested, not confirmed (D-31)"
            )
        total: MapReport = link_known_recordings()
        total += map_videos(Video.objects.all(), auto_confirm=allowed)
        self.stdout.write(total.line())
