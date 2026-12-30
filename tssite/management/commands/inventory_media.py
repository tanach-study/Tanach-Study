import csv
from pathlib import Path

from botocore.exceptions import BotoCoreError, ClientError
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.media import api as media


class Command(BaseCommand):
    help = (
        "Count the recordings library's media afresh (read-only): MP3s with no "
        "teacher or date (unlabeled), MP3s in the bucket that no recording uses "
        "(unused), files the rows point to that are not in the bucket (missing) and "
        "YouTube videos not linked to a class. The unused and missing counts need a "
        "listing of the CDN bucket: --bucket-keys FILE (one key per line, or "
        "`aws s3 ls --recursive` output) or --s3 (lists --bucket, by default the "
        "CDN bucket; needs credentials that may list it, which the app server's "
        "role does not have)."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        source = parser.add_mutually_exclusive_group()
        source.add_argument("--bucket-keys", help="file listing the bucket's keys")
        source.add_argument(
            "--s3", action="store_true", help="list --bucket (read-only)"
        )
        parser.add_argument(
            "--bucket",
            help="the bucket --s3 lists (default: the CDN bucket, the host of "
            "CDN_BASE_URL); a listing of any other bucket gives no missing files",
        )
        parser.add_argument(
            "--channel-videos",
            help="file listing the YouTube channel's videos (ids, addresses or "
            "`yt-dlp --flat-playlist -j` lines); works out which are linked "
            "to a recording and which are not",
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
            choices=["unlabeled", "unused", "missing", "youtube", "unlinked-youtube"],
            help="print that list as CSV instead of the summary",
        )

    def handle(
        self,
        *args: object,
        bucket_keys: str | None,
        s3: bool,
        bucket: str | None,
        channel_videos: str | None,
        prefix: str,
        output: str,
        which: str | None,
        **options: object,
    ) -> None:
        keys: list[str] | None = None
        cdn = media.cdn_bucket()
        listed = (bucket or cdn).lower()
        if bucket and not s3:
            raise CommandError("--bucket goes with --s3")
        if which == "missing" and listed != cdn:
            # Files are missing from the bucket the pages play from, and from no
            # other: checked against the raw upload bucket, nearly every
            # recording would look missing
            raise CommandError(
                f"--list missing needs a listing of the CDN bucket ({cdn}), "
                f"not {listed}"
            )
        if bucket_keys:
            path = Path(bucket_keys)
            if not path.is_file():
                raise CommandError(f"{bucket_keys} is not a file")
            keys = media.bucket_keys_from_lines(
                path.read_text(encoding="utf-8").splitlines()
            )
        elif s3:
            try:
                keys = media.list_bucket_keys(listed, prefix)
            except (BotoCoreError, ClientError) as error:  # no credentials, no access
                raise CommandError(
                    f"could not list s3://{listed}/{prefix}: {error}. The app "
                    "server's role cannot list the CDN bucket: list it where you "
                    "can and pass --bucket-keys FILE"
                ) from error
        if keys is not None and prefix:
            keys = [k for k in keys if k.startswith(prefix)]
        if which in ("unused", "missing") and keys is None:
            raise CommandError(f"--list {which} needs --bucket-keys or --s3")
        channel: list[str] | None = None
        if channel_videos:
            cpath = Path(channel_videos)
            if not cpath.is_file():
                raise CommandError(f"{channel_videos} is not a file")
            channel = media.channel_ids_from_lines(
                cpath.read_text(encoding="utf-8").splitlines()
            )
        if which == "unlinked-youtube" and channel is None:
            raise CommandError("--list unlinked-youtube needs --channel-videos")
        inv = media.build_inventory(keys, channel, prefix, check_missing=listed == cdn)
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
        elif which == "missing":
            w.writerow(["model", "row_id", "field", "key", "where"])
            for m in inv.missing or []:
                w.writerow([m.model, m.row_id, m.field, m.key, m.where])
        elif which == "unlinked-youtube":
            w.writerow(["video_id"])
            for video_id in inv.youtube.unlinked_channel_videos or []:
                w.writerow([video_id])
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
        out(f"No audio and no video         {inv.without_media:>7}")
        out(f"  placeholder test rows        {inv.placeholders:>7}")
        out(f"File and address differ        {len(inv.audio_conflicts):>7}")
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
            if inv.missing is None:
                out("Missing files                  not checked (not the CDN bucket)")
            else:
                out(f"Missing files                  {len(inv.missing):>7}")
                keys_missing = (m.key for m in inv.missing)
                for folder, n in media.top_folder_counts(keys_missing).items():
                    out(f"  {folder:<28} {n:>7}")
        if yt.channel_videos is None:
            out("Channel videos                 not checked (give --channel-videos)")
        else:
            out(f"Channel videos                 {yt.channel_videos:>7}")
            out(f"  linked to a recording        {yt.linked_channel_videos:>7}")
            out(
                f"  not linked to any class      {len(yt.unlinked_channel_videos or []):>7}"
            )
        out(f"Recordings with a video        {yt.recordings_with_video:>7}")
        out(f"  YouTube recordings           {yt.youtube_recordings:>7}")
        out(f"  distinct YouTube videos      {yt.distinct_videos:>7}")
        out(f"  videos on several recordings {yt.shared_videos:>7}")
        out(f"  YouTube, no audio            {yt.youtube_without_audio:>7}")
        out(f"  YouTube address not parsed   {len(yt.unparsable_youtube_urls):>7}")
        out(f"  not YouTube                  {yt.other_video_urls:>7}")
