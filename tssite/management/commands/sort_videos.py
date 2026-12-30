import csv
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media import api as media


def _lines(path: str) -> list[str]:
    file = Path(path)
    if not file.is_file():
        raise CommandError(f"{path} is not a file")
    return file.read_text(encoding="utf-8").splitlines()


class Command(BaseCommand):
    help = (
        "Sort the YouTube channel's videos into site tracks from the playlists "
        "they are in, using tssite/media/data/youtube_playlists.json (read-only: "
        "nothing is written). Give the playlists' videos with --playlist-videos "
        "(`yt-dlp --flat-playlist -j` lines for each playlist, or 'PLAYLIST VIDEO' "
        "pairs). With --channel-videos, videos in no playlist are listed too."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--playlist-videos",
            required=True,
            help="file listing each playlist's videos",
        )
        parser.add_argument(
            "--channel-videos",
            help="file listing the channel's videos (as for inventory_media)",
        )
        parser.add_argument(
            "--check-library",
            action="store_true",
            help="also say whether each track's group and book are in the library",
        )
        parser.add_argument(
            "--format", choices=["summary", "csv"], default="summary", dest="output"
        )

    def handle(
        self,
        *args: object,
        playlist_videos: str,
        channel_videos: str | None,
        check_library: bool,
        output: str,
        **options: object,
    ) -> None:
        mapping = media.playlist_map()
        memberships = media.playlist_memberships_from_lines(_lines(playlist_videos))
        channel = (
            media.channel_ids_from_lines(_lines(channel_videos))
            if channel_videos
            else None
        )
        placements = media.sort_videos(memberships, mapping, channel)
        in_library: dict[media.Track, bool] = {}
        if check_library:
            for p in placements:
                if p.track is not None and p.track not in in_library:
                    in_library[p.track] = media.track_in_library(p.track)

        if output == "csv":
            writer = csv.writer(self.stdout)
            header = ["video_id", "outcome", "track", "playlists", "candidates"]
            writer.writerow([*header, "in_library"] if check_library else header)
            for p in placements:
                row = [
                    p.video_id,
                    p.outcome,
                    p.track.key if p.track else "",
                    " ".join(p.playlists),
                    " | ".join(t.key for t in p.candidates),
                ]
                if check_library:
                    known = in_library.get(p.track) if p.track else None
                    row.append("" if known is None else ("yes" if known else "no"))
                writer.writerow(row)
            return

        out = self.stdout.write
        counts = Counter(p.outcome for p in placements)
        out(f"Videos                         {len(placements):>7}")
        for outcome in ("sorted", "proposed", "conflict", "unmapped", "skipped"):
            out(f"  {outcome:<29}{counts[outcome]:>7}")
        if channel is not None:
            out(f"  {'in no playlist':<29}{counts['no-playlist']:>7}")
        tracks = Counter(
            p.track.key for p in placements if p.outcome == "sorted" and p.track
        )
        if tracks:
            out("Sorted, by track")
            for key, n in sorted(tracks.items()):
                out(f"  {key:<60}{n:>7}")
        unknown = Counter(pid for p in placements for pid in p.unmapped)
        if unknown:
            out("Playlists not in the mapping (add them to youtube_playlists.json)")
            for pid, n in sorted(unknown.items()):
                out(f"  {pid:<60}{n:>7}")
        missing = sorted(t.key for t, ok in in_library.items() if not ok)
        if missing:
            out("Tracks not in the library")
            for key in missing:
                out(f"  {key}")
