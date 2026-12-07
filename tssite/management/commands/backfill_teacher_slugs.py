"""Fill in `Teacher.slug` from the teacher's name, the same way today's
`/teachers/<slug>/` addresses are built (`people.teacher_slug`).

Idempotent: a teacher who already has a slug is left alone, and two teachers
whose names make the same slug are reported and skipped (the column is unique),
so a person can give one of them a different slug in the admin.

    uv run python manage.py backfill_teacher_slugs --dry-run
"""

from django.core.management.base import BaseCommand, CommandParser

from tssite.people.api import Teacher, teacher_slug


class Command(BaseCommand):
    help = "Back-fill Teacher.slug from the teacher's name. Safe to run again."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="show what would change; write nothing",
        )

    def handle(self, *args: object, **options: object) -> None:
        dry_run = bool(options["dry_run"])
        taken = set(Teacher.objects.exclude(slug="").values_list("slug", flat=True))
        filled = skipped = 0
        for teacher in Teacher.objects.filter(slug="").order_by("id"):
            slug = teacher_slug(
                teacher.title, teacher.fname, teacher.mname, teacher.lname
            )
            if slug in taken:
                skipped += 1
                self.stdout.write(
                    f"  skipped {teacher} (id {teacher.pk}): slug {slug!r} is already taken"
                )
                continue
            taken.add(slug)
            filled += 1
            if not dry_run:
                Teacher.objects.filter(pk=teacher.pk).update(slug=slug)
        verb = "would fill" if dry_run else "filled"
        self.stdout.write(
            f"{verb} {filled} slug{'s' if filled != 1 else ''}, "
            f"skipped {skipped}, already set {len(taken) - filled}"
        )
