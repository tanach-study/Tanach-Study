from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.catalog.api import salem


class Command(BaseCommand):
    help = (
        "Import R. Joseph Salem's Daf Yomi archive (Internet Archive) as Talmud "
        "recordings. Safe to run again. --dry-run reports only; --refresh first "
        "rebuilds tssite/catalog/data/salem_archive.json from the archive."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--refresh", action="store_true")

    def handle(
        self, *args: object, dry_run: bool, refresh: bool, **options: object
    ) -> None:
        known = salem.load().items if salem.DATA_FILE.exists() else []
        if refresh:
            items, no_mp3 = salem.refresh(salem.default_fetcher(), known)
            for ident in no_mp3:
                self.stderr.write(f"no MP3 in {ident}")
            salem.DATA_FILE.write_text(salem.dump(items), encoding="utf-8")
            known = items
            self.stdout.write(f"wrote {len(items)} items")
        found = salem.report(known)
        self.stdout.write(f"{len(known)} items, {len(found.mapped)} mapped")
        gaps = ", ".join(f"{m} {d}" for m, d in found.gaps) or "none"
        self.stdout.write(f"{len(found.gaps)} gaps: {gaps}")
        if found.unmapped:
            raise CommandError(
                f"{len(found.unmapped)} unmapped masechtot: {', '.join(found.unmapped)}"
            )
        self.stdout.write("0 unmapped masechtot")
        if dry_run:
            self.stdout.write("dry run: nothing written")
            return
        written = salem.write(found.mapped)
        self.stdout.write(
            f"created {written.created}; already there {written.existing}"
        )
