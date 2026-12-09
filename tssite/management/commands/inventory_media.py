import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media import api as media


class Command(BaseCommand):
    help = (
        "Count the recordings library's media afresh (read-only): MP3s with no "
        "teacher or date (unlabeled), MP3s in the bucket that no recording uses "
        "(unused) and YouTube videos. The unused count needs a bucket listing: "
        "--bucket-keys FILE (one key per line, or `aws s3 ls --recursive` output) "
        "or --s3 (lists the bucket; needs AWS credentials)."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--bucket-keys", help="file listing the bucket's keys")
        source.add_argument(
            "--s3", action="store_true", help="list the bucket (read-only)"
        )
        parser.add_argument(
            "--prefix",
            default="archives/",
            help="only look at bucket keys under this prefix (default archives/; "
            "'' for the whole bucket)",
        )
        parser.add_argument(
            "--format", choices=["table", "json"], default="table", dest="output"
        )
        parser.add_argument(
            "--list",
            dest="which",
            choices=["unlabeled", "unused", "youtube"],
            help="print that list as CSV instead of the summary",
        )

    def handle(
        self,
        *args: object,
        bucket_keys: str | None,
        s3: bool,
        prefix: str,
        output: str,
        which: str | None,
        **options: object,
    ) -> None:
        keys: list[str] | None = None
        if bucket_keys:
            path = Path(bucket_keys)
            if not path.is_file():
                raise CommandError(f"{bucket_keys} is not a file")
            keys = media.bucket_keys_from_lines(
                path.read_text(encoding="utf-8").splitlines()
            )
        elif s3:
            keys = media.list_bucket_keys(prefix)
        if keys is not None and prefix:
            keys = [k for k in keys if k.startswith(prefix)]
        if which == "unused" and keys is None:
            raise CommandError("--list unused needs --bucket-keys or --s3")
        inv = media.build_inventory(keys)
        if which:
            self._csv(inv, which)
        elif output == "json":
            self.stdout.write(inv.to_json())
        else:
            self._table(inv)

    def _csv(self, inv: media.Inventory, which: str) -> None:
        w = csv.writer(self.stdout)
        if which == "unlabeled":
            w.writerow(["recording_id", "where", "audio", "missing"])
            for u in inv.unlabeled:
                w.writerow([u.recording_id, u.where, u.audio, "+".join(u.missing)])
        elif which == "unused":
            w.writerow(["key"])
            for key in inv.unused or []:
                w.writerow([key])
        else:
            w.writerow(["video_id", "recording_ids", "has_audio"])
            for v in inv.youtube.videos:
                w.writerow(
                    [v.video_id, " ".join(map(str, v.recording_ids)), v.has_audio]
                )

    def _table(self, inv: media.Inventory) -> None:
        out = self.stdout.write
        yt = inv.youtube
        out(f"Recordings                     {inv.recordings:>7}")
        out(f"  with an MP3                  {inv.recordings_with_mp3:>7}")
        out(f"Unlabeled MP3s                 {len(inv.unlabeled):>7}")
        for reason, n in inv.unlabeled_by_reason().items():
            out(f"  missing {reason:<20} {n:>7}")
        out(f"MP3s used by recordings        {inv.referenced_mp3s:>7}")
        if inv.unused is None:
            out(
                "Unused MP3s                    not checked (give --bucket-keys or --s3)"
            )
        else:
            out(f"MP3s in the bucket             {inv.bucket_mp3s:>7}")
            out(f"Unused MP3s                    {len(inv.unused):>7}")
            for folder, n in media.top_folder_counts(inv.unused).items():
                out(f"  {folder:<28} {n:>7}")
        out(f"Recordings with a video        {yt.recordings_with_video:>7}")
        out(f"  YouTube recordings           {yt.youtube_recordings:>7}")
        out(f"  distinct YouTube videos      {yt.distinct_videos:>7}")
        out(f"  videos on several recordings {yt.shared_videos:>7}")
        out(f"  YouTube, no audio            {yt.youtube_without_audio:>7}")
        out(f"  YouTube address not parsed   {len(yt.unparsable_youtube_urls):>7}")
        out(f"  not YouTube                  {yt.other_video_urls:>7}")
