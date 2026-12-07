"""Spec 30: what each class is about: description and topics, in feeds, pages,
the admin and the CSV import."""

import datetime
import io
import re
import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from tssite.catalog.api import descriptions
from tssite.media.api import Recording, normalize_topics, topic_hebrew
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

WHEN = datetime.datetime(2025, 3, 1, 12, tzinfo=datetime.UTC)
FEEDS = (
    "/feeds/rss/tanach-study",
    "/feeds/atom/tanach-study",
    "/feeds/podcast/tanach-study",
    "/feeds/rss/all",
    "/feeds/podcast/mishna-study",
    "/feeds/podcast/parasha-study",
    "/feeds/rss/talmud-study",
)
ABOUT = "Gideon's call; why a winepress; the fleece test"


def teacher(first: str, last: str) -> Teacher:
    return Teacher.objects.create(
        title="Rabbi", fname=first, lname=last, short_bio="", long_bio=""
    )


class TopicTests(TestCase):
    def test_tags_are_cleaned(self) -> None:
        self.assertEqual(
            normalize_topics(" Courage, leadership ;  The Fleece   Test|courage\n"),
            ["courage", "leadership", "the fleece test"],
        )
        self.assertEqual(normalize_topics(["A", "a", " b "]), ["a", "b"])
        self.assertEqual(normalize_topics(""), [])
        self.assertEqual(len(normalize_topics(",".join(str(n) for n in range(40)))), 12)

    def test_the_hebrew_display_name_is_optional(self) -> None:
        self.assertEqual(topic_hebrew("courage"), "אומץ")
        self.assertEqual(topic_hebrew("the fleece test"), "")


class FeedTests(TestCase):
    def setUp(self) -> None:
        who = teacher("Alex", "Israel")
        self.nach = make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            teacher=who,
            date=WHEN,
            audio="archives/nach/shofetim-6.mp3",
        )
        self.mishna = make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="1",
            teacher=who,
            date=WHEN,
            audio="archives/mishna/peah-1.mp3",
        )
        self.torah = make_recording(
            division="torah",
            section="shemot",
            unit="tetzave",
            part="1",
            teacher=who,
            date=WHEN,
            audio="archives/torah/tetzave.mp3",
        )
        self.talmud = make_recording(
            division="talmud",
            segment="moed",
            section="berakhot",
            unit="2",
            teacher=who,
            date=WHEN,
            audio="archives/talmud/ber-2.mp3",
        )

    def bodies(self) -> dict[str, str]:
        found = {}
        for path in FEEDS:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            # the feed says when it was built, to the second
            found[path] = re.sub(
                r"<lastBuildDate>[^<]*</lastBuildDate>", "", response.content.decode()
            )
        return found

    def test_a_description_appears_in_every_feed_and_clearing_it_restores_today_s_text(
        self,
    ) -> None:
        before = self.bodies()
        for recording in (self.nach, self.mishna, self.torah, self.talmud):
            Recording.objects.filter(pk=recording.pk).update(description=ABOUT)
        during = self.bodies()
        for path in FEEDS:
            self.assertIn("winepress", during[path], path)
            self.assertNotIn("winepress", before[path], path)
        for recording in (self.nach, self.mishna, self.torah, self.talmud):
            Recording.objects.filter(pk=recording.pk).update(description="")
        self.assertEqual(self.bodies(), before)

    def test_a_description_is_escaped_in_the_feed(self) -> None:
        Recording.objects.filter(pk=self.nach.pk).update(
            description="Gideon & <script>alert(1)</script>\nsecond line"
        )
        body = self.client.get("/feeds/rss/tanach-study").content.decode()
        self.assertNotIn("<script>", body)
        self.assertIn("&amp;lt;script&amp;gt;", body)
        self.assertIn("Gideon &amp;amp; ", body)
        self.assertIn("second line", body)


@override_settings(**CDN_STORAGE)
class PageTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(
            unit="1", teacher=teacher("Alex", "Israel"), audio="a/1.mp3"
        )
        Recording.objects.filter(pk=self.recording.pk).update(
            description="Joshua is told to be strong.",
            topics=["courage", "the fleece test"],
        )

    def test_the_perek_rail_says_what_the_class_is_about(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(
            response,
            '<p class="rail-about" dir="auto">Joshua is told to be strong.</p>',
        )
        self.assertContains(
            response,
            '<li>courage <span lang="he" dir="rtl">אומץ</span></li>',
            html=False,
        )
        self.assertContains(response, "<li>the fleece test</li>", html=False)

    def test_a_class_with_nothing_written_shows_nothing_extra(self) -> None:
        Recording.objects.filter(pk=self.recording.pk).update(description="", topics=[])
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertNotContains(response, "rail-about")
        self.assertNotContains(response, 'class="topic-tags"')

    def test_the_library_row_shows_the_tags(self) -> None:
        response = self.client.get("/library/")
        self.assertContains(response, "Joshua is told to be strong.")
        self.assertContains(response, "אומץ")
        self.assertContains(response, "topic-tags")

    def test_search_finds_a_class_by_its_topic(self) -> None:
        self.assertContains(
            self.client.get("/search/", {"q": "fleece"}),
            "/tanach-study/perakim/yehoshua/1/",
        )


class AdminTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(unit="1", teacher=teacher("Alex", "Israel"))
        self.client.force_login(
            User.objects.create_superuser("boss", "b@example.com", "x")
        )

    def form(self, **extra: object) -> dict[str, object]:
        base: dict[str, object] = {
            "part": self.recording.part_id,
            "series": self.recording.series_id,
            "teacher": self.recording.teacher_id,
            "media_status": "unchecked",
            "description": "",
            "topics_text": "",
            "teamim_readings-TOTAL_FORMS": 0,
            "teamim_readings-INITIAL_FORMS": 0,
            "teamim_readings-MIN_NUM_FORMS": 0,
            "teamim_readings-MAX_NUM_FORMS": 1000,
        }
        base.update(extra)
        return base

    def test_tags_are_typed_as_text_and_stored_as_a_clean_list(self) -> None:
        url = f"/admin/tssite/recording/{self.recording.pk}/change/"
        page = self.client.get(url)
        self.assertContains(page, 'name="topics_text"')
        self.assertContains(page, 'dir="auto"')
        response = self.client.post(
            url,
            self.form(
                description="About Gideon.",
                topics_text=" Courage, the fleece test ,courage",
            ),
        )
        self.assertEqual(
            response.status_code,
            302,
            getattr(response, "context", None)
            and response.context["adminform"].form.errors,
        )
        self.recording.refresh_from_db()
        self.assertEqual(self.recording.description, "About Gideon.")
        self.assertEqual(self.recording.topics, ["courage", "the fleece test"])
        self.assertContains(self.client.get(url), 'value="courage, the fleece test"')

    def test_the_needs_a_description_filter(self) -> None:
        other = make_recording(unit="2", teacher=self.recording.teacher)
        Recording.objects.filter(pk=other.pk).update(description="Written.")
        need = self.client.get("/admin/tssite/recording/?described=no")
        self.assertContains(
            need, f"/admin/tssite/recording/{self.recording.pk}/change/"
        )
        self.assertNotContains(need, f"/admin/tssite/recording/{other.pk}/change/")
        done = self.client.get("/admin/tssite/recording/?described=yes")
        self.assertContains(done, f"/admin/tssite/recording/{other.pk}/change/")


class ImportTests(TestCase):
    def setUp(self) -> None:
        self.alex = teacher("Alex", "Israel")
        self.ikey = teacher("Ikey", "Tawil")
        self.a = make_recording(section="shofetim", unit="6", teacher=self.alex)
        self.b = make_recording(
            section="shofetim", unit="6", teacher=self.ikey, series="second"
        )
        self.c = make_recording(section="shofetim", unit="7", teacher=self.alex)
        self.mishna = make_recording(
            division="mishna",
            segment="zeraim",
            section="peah",
            unit="1",
            part="2",
            teacher=self.alex,
        )

    CSV = (
        "program,sefer,perek,part,teacher,description,topics\n"
        "tanach,shofetim,7,,,Deborah and Barak,leadership; courage\n"
        "tanach,shofetim,6,,israel,Gideon's call,the fleece test\n"
        "tanach,shofetim,6,,,Both of them,\n"
        "tanach,shofetim,99,,,Nowhere,\n"
        "mishna,peah,1,2,,The corner of the field,gifts to the poor\n"
    )

    def test_rows_are_matched_and_applied(self) -> None:
        report = descriptions.import_descriptions(self.CSV)
        self.assertEqual((report.updated, report.unchanged), (3, 0))
        self.assertEqual(len(report.unmatched), 1)
        self.assertIn("row 5", report.unmatched[0])
        self.assertEqual(len(report.ambiguous), 1)
        self.assertIn("row 4", report.ambiguous[0])
        self.assertIn(str(self.a.pk), report.ambiguous[0])
        for recording, text, topics in (
            (self.c, "Deborah and Barak", ["leadership", "courage"]),
            (self.a, "Gideon's call", ["the fleece test"]),
            (self.mishna, "The corner of the field", ["gifts to the poor"]),
        ):
            recording.refresh_from_db()
            self.assertEqual((recording.description, recording.topics), (text, topics))
        self.b.refresh_from_db()
        self.assertEqual(self.b.description, "")

    def test_importing_twice_changes_nothing(self) -> None:
        descriptions.import_descriptions(self.CSV)
        again = descriptions.import_descriptions(self.CSV)
        self.assertEqual((again.updated, again.unchanged), (0, 3))

    def test_a_blank_cell_leaves_what_is_there(self) -> None:
        Recording.objects.filter(pk=self.a.pk).update(
            description="Kept.", topics=["kept"]
        )
        descriptions.import_descriptions(
            f"recording_id,description,topics\n{self.a.pk},,\n"
        )
        self.a.refresh_from_db()
        self.assertEqual((self.a.description, self.a.topics), ("Kept.", ["kept"]))

    def test_a_recording_id_names_one_class(self) -> None:
        report = descriptions.import_descriptions(
            f"recording_id,description\n{self.b.pk},Second round\nabc,x\n{self.b.pk + 999},y\n"
        )
        self.assertEqual(report.updated, 1)
        self.assertEqual(len(report.unmatched), 2)

    def test_a_dry_run_changes_nothing(self) -> None:
        report = descriptions.import_descriptions(self.CSV, dry_run=True)
        self.assertEqual(report.updated, 3)
        self.assertEqual(Recording.objects.exclude(description="").count(), 0)

    def test_a_wrong_header_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            descriptions.import_descriptions("a,b\n1,2\n")

    def test_the_command(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.csv"
            path.write_text(self.CSV, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            call_command("import_descriptions", str(path), stdout=out, stderr=err)
            self.assertIn(
                "updated 3; unchanged 0; no match 1; ambiguous 1", out.getvalue()
            )
            self.assertIn("row 5", err.getvalue())
            with self.assertRaises(CommandError):
                call_command("import_descriptions", str(Path(folder) / "missing.csv"))
