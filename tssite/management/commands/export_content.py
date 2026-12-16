import datetime
import tempfile
import time
from pathlib import Path

import boto3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite import content_export


class Command(BaseCommand):
    help = (
        "Write the site's content (classes, teachers, schedules; never users, "
        "sessions or anything a learner did) as a gzipped JSON fixture for "
        "`manage.py loaddata`. With --upload it also puts it in S3."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--output",
            type=Path,
            help="Where to write the .json.gz (default: the dated name in a temporary "
            "directory, removed after an upload).",
        )
        parser.add_argument(
            "--upload", action="store_true", help="Upload to the S3 bucket as well."
        )
        parser.add_argument("--bucket", default=content_export.DEFAULT_BUCKET)
        parser.add_argument("--prefix", default=content_export.DEFAULT_PREFIX)

    def handle(
        self,
        *args: object,
        output: Path | None,
        upload: bool,
        bucket: str,
        prefix: str,
        **options: object,
    ) -> None:
        if output is None and not upload:
            raise CommandError("Pass --output to keep the file, or --upload.")
        started = time.time()
        try:
            size = self.export(output, upload, bucket, prefix)
        except BaseException:
            content_export.record_result(
                success=False, started=started, finished=time.time()
            )
            raise
        content_export.record_result(
            success=True, started=started, finished=time.time(), size=size
        )

    def export(
        self, output: Path | None, upload: bool, bucket: str, prefix: str
    ) -> int:
        today = datetime.datetime.now(datetime.UTC).date()
        with tempfile.TemporaryDirectory() as scratch:
            path = output or Path(scratch) / content_export.dump_name(today)
            size = content_export.write_dump(path)
            self.stdout.write(f"Wrote {path} ({size} bytes)")
            if not upload:
                return size
            client = boto3.client("s3", region_name=settings.AWS_REGION)
            keys = content_export.upload_dump(client, path, bucket, prefix, today)
        for key in keys:
            self.stdout.write(f"Uploaded s3://{bucket}/{key}")
        return size
