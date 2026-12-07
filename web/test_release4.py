"""Spec 26: the release 4 tables (one migration for the whole week) and the
teacher slug back-fill."""

import io

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings

from tssite.catalog.api import teachers
from tssite.content.api import (
    BookIntro,
    ExternalLink,
    ExternalResource,
    Language,
    Status,
)
from tssite.media.api import Recording
from tssite.people.api import Teacher, teacher_slug
from tssite.testing import CDN_STORAGE, make_recording

# The people who teach on the site today: the 54 teachers with a playable lesson
# in the library audit, and the readers, as (title, first, middle, last). Two of
# them are one person written two ways ("Joey Mizrahi" and "Joey M. Mizrachi").
PEOPLE: list[tuple[str, str, str | None, str]] = [
    ("Mr.", "Jesse", None, "Salem"),
    ("Mr.", "Joseph", None, "Salem"),
    ("Rabbi", "Ikey", None, "Tawil"),
    ("Mr.", "Joey", None, "Soffer"),
    ("Mr.", "Max", None, "Tawil"),
    ("Mr.", "Ovadia", None, "Sutton"),
    ("Rabbi", "Yitzchak", None, "Etshalom"),
    ("Mr.", "Abe", None, "Manopla"),
    ("Mr.", "Raymond", None, "Cohen"),
    ("Rabbi", "Shimon", None, "Alouf"),
    ("Rabbi", "Shabtai", None, "Sabato"),
    ("Rabbi", "Harold", None, "Sutton"),
    ("Rabbi", "Albert", None, "Setton"),
    ("Mr.", "Ezra", None, "Dweck"),
    ("Mr.", "Eddie", None, "Mishaan"),
    ("Rabbi", "David", None, "Tawil"),
    ("Rabbi", "Ike", None, "Hanon"),
    ("Rabbi", "Joey", None, "Mizrahi"),
    ("Rabbi", "Alex", None, "Israel"),
    ("Rabbi", "Menachem", None, "Leibtag"),
    ("Mrs.", "Shani", None, "Taragin"),
    ("Mrs.", "Marjorie", None, "Salem"),
    ("Mr.", "Nachliel", None, "Selavan"),
    ("Rabbi", "Yoni", None, "Grossman"),
    ("Rabbi", "Avraham", None, "Benhamu"),
    ("Rabbi", "Joseph", None, "Beyda"),
    ("Mr.", "Josh", None, "Setton"),
    ("Rabbi", "Gad", None, "Dishi"),
    ("Mr.", "Abie", None, "Shomer"),
    ("Mrs.", "Gitta", None, "Neufeld"),
    ("Mr.", "Joey", None, "Pinhas"),
    ("Rabbi", "Joseph", None, "Dana"),
    ("Rabbi", "Jonathan", None, "Snowbell"),
    ("Mr.", "Mickey", None, "Abraham"),
    ("Mr.", "Steven", None, "Cohen"),
    ("Mrs.", "Rebecca", None, "Cohen"),
    ("Mrs.", "Neima", None, "Novetsky"),
    ("Ms.", "Adele", None, "Chabot"),
    ("Dr.", "Yehudi", None, "Felman"),
    ("Rabbi", "Joseph", None, "Dweck"),
    ("Dr.", "Avigail", None, "Rock"),
    ("Dr.", "Yael", None, "Ziegler"),
    ("Rabbi", "Michael", None, "Hattin"),
    ("Rabbi", "Saul", None, "Kassin"),
    ("Rabbi", "Mayer", None, "Barnathan"),
    ("Rabbi", "Joey", "M.", "Mizrachi"),
    ("Rabbi", "Ralph", None, "Tawil"),
    ("Mr.", "David", "A.", "Cohen"),
    ("Mr.", "Edward", None, "Azrak"),
    ("Mrs.", "Miriam", None, "Tawil"),
    ("Rabbi", "Shelomo", None, "Levy"),
    ("Rabbi", "Nathan", None, "Dweck"),
    ("Mr.", "Elliot", None, "Levy"),
    ("Mr.", "Mickey", None, "Kairey"),
]


class OldCodePathTests(TestCase):
    """The previous release does not know the new columns and keeps inserting
    while a deploy runs."""

    def test_the_previous_release_can_still_insert_a_teacher(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_teacher (title, fname, lname, short_bio, long_bio)"
                " VALUES (%s, %s, %s, %s, %s)",
                ["Mr.", "Old", "Code", "", ""],
            )
            cursor.execute(
                "INSERT INTO tssite_teacher (title, fname, lname, short_bio, long_bio)"
                " VALUES (%s, %s, %s, %s, %s)",
                ["Mr.", "Older", "Code", "", ""],
            )
        teacher = Teacher.objects.get(fname="Old")
        self.assertEqual(teacher.slug, "")
        self.assertEqual(teacher.tradition, "")
        self.assertEqual(
            (teacher.website_url, teacher.podcast_url, teacher.youtube_url),
            ("", "", ""),
        )
        self.assertTrue(teacher.is_active)
        # two old-code rows with no slug do not collide on the unique slug
        self.assertEqual(Teacher.objects.filter(slug="").count(), 2)

    def test_the_previous_release_can_still_insert_a_recording(self) -> None:
        part = make_recording().part
        series_id = Recording.objects.get().series_id
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_recording (part_id, series_id) VALUES (%s, %s)",
                [part.pk, series_id],
            )
        row = Recording.objects.exclude(description="x").order_by("-id").first()
        assert row is not None
        self.assertEqual(row.description, "")
        self.assertEqual(row.topics, [])
        self.assertIsNone(row.duration_seconds)

    def test_old_code_can_insert_the_new_tables_with_only_the_required_columns(
        self,
    ) -> None:
        book = make_recording().part.unit.book
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_bookintro (book_id, language) VALUES (%s, %s)",
                [book.pk, "en"],
            )
            cursor.execute(
                "INSERT INTO tssite_externalresource (key, name) VALUES (%s, %s)",
                ["sefaria", "Sefaria"],
            )
        intro = BookIntro.objects.get()
        self.assertEqual(intro.status, Status.DRAFT)
        self.assertEqual((intro.summary, intro.timeline, intro.map_url), ("", "", ""))
        resource = ExternalResource.objects.get()
        self.assertEqual(resource.permission, ExternalResource.Permission.LINK_ONLY)
        self.assertEqual(resource.kind, ExternalResource.Kind.TEXT)


class ModelTests(TestCase):
    def test_a_slug_is_unique_once_it_is_set(self) -> None:
        Teacher.objects.create(title="Mr.", fname="A", lname="B", slug="mr-a-b")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Teacher.objects.create(title="Mr.", fname="A", lname="B", slug="mr-a-b")
        Teacher.objects.create(title="Mr.", fname="C", lname="D")
        Teacher.objects.create(title="Mr.", fname="E", lname="F")  # empty twice is fine

    def test_one_intro_per_book_and_language(self) -> None:
        book = make_recording().part.unit.book
        BookIntro.objects.create(book=book, language=Language.ENGLISH)
        BookIntro.objects.create(book=book, language=Language.HEBREW, body="בראשית")
        with self.assertRaises(IntegrityError), transaction.atomic():
            BookIntro.objects.create(book=book, language=Language.ENGLISH)
        self.assertEqual(BookIntro.objects.get(language="he").body, "בראשית")

    def test_a_link_starts_as_a_draft_and_belongs_to_a_perek(self) -> None:
        unit = make_recording().part.unit
        sefaria = ExternalResource.objects.create(key="sefaria", name="Sefaria")
        link = ExternalLink.objects.create(
            resource=sefaria, unit=unit, url="https://www.sefaria.org/Judges.6"
        )
        self.assertEqual(link.status, Status.DRAFT)
        self.assertEqual(link.synopsis, "")
        self.assertEqual(list(unit.external_links.all()), [link])
        sefaria.delete()
        self.assertFalse(ExternalLink.objects.exists())

    def test_recording_topics_hold_a_list(self) -> None:
        recording = make_recording()
        recording.topics = ["Gideon", "idolatry"]
        recording.description = "Gideon is called."
        recording.duration_seconds = 1830
        recording.save()
        recording.refresh_from_db()
        self.assertEqual(recording.topics, ["Gideon", "idolatry"])


@override_settings(**CDN_STORAGE)
class BackfillTests(TestCase):
    def make_people(self) -> list[Teacher]:
        made = []
        for n, (title, first, middle, last) in enumerate(PEOPLE, 1):
            teacher = Teacher.objects.create(
                title=title, fname=first, mname=middle, lname=last
            )
            make_recording(unit=str(n), teacher=teacher, audio=f"y/{n}.mp3")
            made.append(teacher)
        return made

    def run_command(self, *args: str) -> str:
        out = io.StringIO()
        call_command("backfill_teacher_slugs", *args, stdout=out)
        return out.getvalue()

    def test_there_are_54_distinct_people(self) -> None:
        self.assertEqual(len(PEOPLE), 54)
        self.assertEqual(len(set(PEOPLE)), 54)

    def test_it_gives_every_teacher_the_slug_their_page_uses_today(self) -> None:
        self.make_people()
        before = {t.pk: teachers.slug_of(t) for t in Teacher.objects.all()}
        output = self.run_command()
        self.assertIn("filled 54 slugs, skipped 0, already set 0", output)
        for teacher in Teacher.objects.all():
            self.assertEqual(teacher.slug, before[teacher.pk])
            self.assertEqual(
                teacher.slug,
                teacher_slug(
                    teacher.title, teacher.fname, teacher.mname, teacher.lname
                ),
            )
        self.assertEqual(Teacher.objects.filter(slug="").count(), 0)
        self.assertEqual(
            Teacher.objects.get(fname="Joey", mname="M.").slug, "rabbi-joey-m-mizrachi"
        )
        self.assertEqual(Teacher.objects.get(fname="Jesse").slug, "mr-jesse-salem")

    def test_each_slug_opens_the_teachers_page(self) -> None:
        self.make_people()
        self.run_command()
        for slug in Teacher.objects.values_list("slug", flat=True):
            self.assertEqual(
                self.client.get(f"/teachers/{slug}/").status_code, 200, slug
            )

    def test_running_it_again_changes_nothing(self) -> None:
        self.make_people()
        self.run_command()
        snapshot = dict(Teacher.objects.values_list("pk", "slug"))
        output = self.run_command()
        self.assertIn("filled 0 slugs, skipped 0, already set 54", output)
        self.assertEqual(dict(Teacher.objects.values_list("pk", "slug")), snapshot)

    def test_dry_run_writes_nothing(self) -> None:
        self.make_people()
        output = self.run_command("--dry-run")
        self.assertIn("would fill 54 slugs", output)
        self.assertEqual(Teacher.objects.exclude(slug="").count(), 0)

    def test_a_slug_a_person_chose_is_kept_and_a_clash_is_skipped_and_reported(
        self,
    ) -> None:
        mine = Teacher.objects.create(
            title="Mr.", fname="Jesse", lname="Salem", slug="jesse"
        )
        same_name = Teacher.objects.create(title="Mr.", fname="Jesse", lname="Salem")
        twin_a = Teacher.objects.create(title="Mrs.", fname="Dina", lname="Katz")
        twin_b = Teacher.objects.create(title="Mrs.", fname="Dina", lname="Katz")
        output = self.run_command()
        mine.refresh_from_db()
        self.assertEqual(mine.slug, "jesse")
        # the same name as a chosen slug is not a clash: its own slug is free
        same_name.refresh_from_db()
        self.assertEqual(same_name.slug, "mr-jesse-salem")
        # two rows with one name: the first gets the slug, the second is reported
        twin_a.refresh_from_db()
        twin_b.refresh_from_db()
        self.assertEqual(twin_a.slug, "mrs-dina-katz")
        self.assertEqual(twin_b.slug, "")
        self.assertIn(f"skipped {twin_b} (id {twin_b.pk})", output)
        self.assertIn("filled 2 slugs, skipped 1, already set 1", output)


class AdminTests(TestCase):
    def setUp(self) -> None:
        self.admin = User.objects.create_superuser("boss", "boss@example.com", "x")
        self.client.force_login(self.admin)
        self.unit = make_recording().part.unit
        self.resource = ExternalResource.objects.create(
            key="alhatorah", name="AlHaTorah"
        )
        self.bare = ExternalLink.objects.create(
            resource=self.resource, unit=self.unit, url="https://www.alhatorah.org/a"
        )
        self.written = ExternalLink.objects.create(
            resource=self.resource,
            unit=self.unit,
            url="https://www.alhatorah.org/b",
            synopsis="What is Gideon afraid of?",
        )

    def test_the_new_pages_open(self) -> None:
        for path in (
            "/admin/tssite/teacher/",
            "/admin/tssite/teacher/add/",
            "/admin/tssite/bookintro/add/",
            "/admin/tssite/externalresource/",
            "/admin/tssite/externalresource/add/",
            "/admin/tssite/externallink/",
            "/admin/tssite/externallink/add/",
        ):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_the_needs_synopsis_filter(self) -> None:
        missing = self.client.get("/admin/tssite/externallink/?synopsis=missing")
        self.assertContains(missing, "alhatorah.org/a")
        self.assertNotContains(missing, "alhatorah.org/b")
        written = self.client.get("/admin/tssite/externallink/?synopsis=written")
        self.assertContains(written, "alhatorah.org/b")
        self.assertNotContains(written, "alhatorah.org/a")

    def test_publishing_skips_a_link_with_no_synopsis(self) -> None:
        response = self.client.post(
            "/admin/tssite/externallink/",
            {
                "action": "publish_selected",
                "_selected_action": [self.bare.pk, self.written.pk],
            },
            follow=True,
        )
        self.assertContains(response, "Published 1.")
        self.assertContains(response, "1 have no synopsis yet")
        self.bare.refresh_from_db()
        self.written.refresh_from_db()
        self.assertEqual(self.bare.status, Status.DRAFT)
        self.assertEqual(self.written.status, Status.PUBLISHED)

    def test_the_intro_form_text_is_directionless_until_typed(self) -> None:
        page = self.client.get("/admin/tssite/bookintro/add/")
        self.assertContains(page, 'dir="auto"', count=4)
