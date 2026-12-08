"""Spec 28: the library: every recording, filtered by program, teacher and sefer."""

import datetime
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.media.api import Recording, TeamimReading, Video, VideoLink
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording


def teacher(first: str, last: str, tradition: str = "") -> Teacher:
    return Teacher.objects.create(
        title="Rabbi",
        fname=first,
        lname=last,
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


@override_settings(**CDN_STORAGE)
class LibraryTests(TestCase):
    def setUp(self) -> None:
        self.alex = teacher("Alex", "Israel", Teacher.Tradition.ASHKENAZIC)
        self.ikey = teacher("Ikey", "Tawil", Teacher.Tradition.SEPHARDIC)
        self.shofetim = make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            teacher=self.alex,
            audio="a/1.mp3",
        )
        self.shofetim_ikey = make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            teacher=self.ikey,
            series="second",
            audio="a/2.mp3",
        )
        self.yehoshua = make_recording(unit="1", teacher=self.alex, audio="a/3.mp3")
        self.tehillim = make_recording(
            division="ketuvim",
            section="tehillim",
            section_title="Tehillim",
            unit="23",
            teacher=self.ikey,
            audio="a/4.mp3",
        )
        self.parasha = make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="vayeshev",
            unit_title="Vayeshev",
            part="2",
            teacher=self.ikey,
            audio="a/5.mp3",
        )
        self.mishna = make_recording(
            division="mishna",
            segment="moed",
            section="berakhot",
            section_title="Berakhot",
            unit="1",
            part="2",
            teacher=self.alex,
            audio="a/6.mp3",
        )
        self.talmud = make_recording(
            division="talmud",
            segment="moed",
            section="berakhot",
            section_title="Berakhot",
            unit="2",
            teacher=self.ikey,
            audio="a/7.mp3",
        )
        Recording.objects.filter(pk=self.shofetim.pk).update(
            duration_seconds=1500, description="Gideon and the Midianites."
        )
        item = Video.objects.create(
            youtube_id="V1", title="Gideon", channel="Tanach Study"
        )
        VideoLink.objects.create(
            video=item, unit=self.shofetim.part.unit, status=VideoLink.Status.CONFIRMED
        )
        TeamimReading.objects.create(recording=self.yehoshua, reader=self.ikey)

    def ids(self, **query: str) -> list[int]:
        response = self.client.get("/library/", query)
        self.assertEqual(response.status_code, 200)
        return [row.id for row in response.context["page"].rows]

    def test_english_counts_keep_their_order_inside_a_right_to_left_page(self) -> None:
        # the Hebrew page showed "of 760 recordings 50-1" before this
        response = self.client.get("/library/")
        self.assertContains(response, '<p class="library-count" dir="ltr">')
        self.assertContains(response, '<p class="library-lede" dir="auto">')

    def test_everything_is_listed_without_a_filter(self) -> None:
        self.assertEqual(len(self.ids()), 7)

    def test_each_program_has_its_own_recordings(self) -> None:
        cases = {
            "tanach": {self.shofetim.pk, self.shofetim_ikey.pk, self.yehoshua.pk},
            "tehillim": {self.tehillim.pk},
            "parasha": {self.parasha.pk},
            "mishna": {self.mishna.pk},
            "talmud": {self.talmud.pk},
        }
        for program, expected in cases.items():
            self.assertEqual(set(self.ids(program=program)), expected, program)

    def test_teacher_and_sefer_together(self) -> None:
        self.assertEqual(
            self.ids(teacher="rabbi-alex-israel", sefer="shofetim"), [self.shofetim.pk]
        )
        self.assertEqual(
            set(self.ids(teacher="rabbi-alex-israel")),
            {self.shofetim.pk, self.yehoshua.pk, self.mishna.pk},
        )
        self.assertEqual(self.ids(teacher="rabbi-alex-israel", program="tehillim"), [])

    def test_has_a_video_and_has_teamim(self) -> None:
        self.assertEqual(
            set(self.ids(video="1")), {self.shofetim.pk, self.shofetim_ikey.pk}
        )
        self.assertEqual(self.ids(teamim="1"), [self.yehoshua.pk])
        self.assertEqual(self.ids(video="1", teamim="1"), [])
        Recording.objects.filter(pk=self.tehillim.pk).update(
            video_url="https://youtu.be/x"
        )
        self.assertIn(self.tehillim.pk, self.ids(video="1"))

    def test_every_combination_agrees_with_the_data(self) -> None:
        everything = list(
            Recording.objects.select_related("teacher", "part__unit__book")
        )
        for teacher_slug, who in (("", None), ("rabbi-ikey-tawil", self.ikey)):
            for sefer in ("", "shofetim", "tehillim"):
                for video in ("", "1"):
                    query = {
                        key: value
                        for key, value in (
                            ("teacher", teacher_slug),
                            ("sefer", sefer),
                            ("video", video),
                        )
                        if value
                    }
                    expected = {
                        r.pk
                        for r in everything
                        if (who is None or r.teacher_id == who.pk)
                        and (not sefer or r.part.unit.book.slug == sefer)
                        and (not video or r.part.unit.slug == "6")
                    }
                    self.assertEqual(set(self.ids(**query)), expected, query)

    def test_the_rows_say_what_they_are(self) -> None:
        response = self.client.get("/library/", {"sefer": "shofetim", "sort": "newest"})
        self.assertContains(response, "Shofetim 6")
        self.assertContains(response, "Rabbi Alex Israel")
        self.assertContains(response, "25 min")
        self.assertContains(response, "Gideon and the Midianites.")
        self.assertContains(response, 'class="lesson-badge"')
        self.assertContains(response, "<audio", count=2)
        self.assertContains(response, f'data-recording-id="{self.shofetim.pk}"')
        response = self.client.get("/library/", {"sefer": "yehoshua"})
        self.assertContains(response, "יהושע א׳")

    def test_sephardic_teachers_come_first_within_a_sefer(self) -> None:
        # Alex Israel's class was made first, Ikey Tawil's second
        self.assertEqual(
            self.ids(sefer="shofetim"), [self.shofetim_ikey.pk, self.shofetim.pk]
        )

    def test_newest_first(self) -> None:
        Recording.objects.filter(pk=self.talmud.pk).update(
            date=datetime.datetime(2030, 5, 1, tzinfo=datetime.UTC)
        )
        Recording.objects.filter(pk=self.mishna.pk).update(
            date=datetime.datetime(2030, 6, 1, tzinfo=datetime.UTC)
        )
        self.assertEqual(self.ids(sort="newest")[:2], [self.mishna.pk, self.talmud.pk])

    def test_nothing_found_offers_a_way_back(self) -> None:
        response = self.client.get(
            "/library/", {"program": "talmud", "sefer": "shofetim"}
        )
        self.assertContains(response, "No recordings match these filters")
        self.assertContains(response, 'href="/library/?program=talmud"')
        self.assertContains(response, "Show everything in this program")

    def test_odd_parameters_are_ignored(self) -> None:
        for query in (
            {"program": "nope"},
            {"page": "abc"},
            {"page": "-3"},
            {"sort": "random"},
            {"page": "999"},
        ):
            self.assertEqual(
                self.client.get("/library/", query).status_code, 200, query
            )
        self.assertEqual(len(self.ids(program="nope")), 7)

    def test_the_chips_show_the_programs_that_have_recordings(self) -> None:
        response = self.client.get("/library/")
        self.assertContains(response, "Parasha Plus", count=0)
        self.assertContains(response, "תנ״ך")
        self.assertContains(response, "/library/?program=tehillim")
        self.assertContains(response, 'aria-current="page">Everything')
        response = self.client.get("/library/", {"program": "mishna"})
        self.assertContains(response, 'aria-current="page">Mishna')

    def test_the_filter_lists_follow_the_program(self) -> None:
        page = self.client.get("/library/", {"program": "tanach"}).context["page"]
        self.assertEqual([o.value for o in page.sefarim], ["shofetim", "yehoshua"])
        self.assertEqual(page.sefarim[1].hebrew, "יהושע")
        # Sephardic teachers first
        self.assertEqual(
            [o.label for o in page.teachers], ["Rabbi Ikey Tawil", "Rabbi Alex Israel"]
        )

    def test_the_filters_are_a_plain_get_form(self) -> None:
        response = self.client.get("/library/", {"teacher": "rabbi-alex-israel"})
        self.assertContains(response, '<form action="/library/" method="get">')
        self.assertContains(response, '<details class="library-filters" open>')
        self.assertContains(response, "Clear filters")
        closed = self.client.get("/library/")
        self.assertContains(closed, '<details class="library-filters">')

    def test_the_page_is_public_and_cached(self) -> None:
        response = self.client.get("/library/")
        self.assertIn("public", response["Cache-Control"])
        self.assertContains(self.client.get("/teachers/"), 'href="/library/"')


@override_settings(**CDN_STORAGE)
class LibraryPagingTests(TestCase):
    def setUp(self) -> None:
        self.ikey = teacher("Ikey", "Tawil", Teacher.Tradition.SEPHARDIC)
        for number in range(1, 61):
            make_recording(unit=str(number), teacher=self.ikey, audio=f"a/{number}.mp3")

    def test_fifty_to_a_page(self) -> None:
        first = self.client.get("/library/")
        self.assertEqual(len(first.context["page"].rows), 50)
        self.assertContains(first, "1–50 of 60 recordings")
        self.assertContains(first, 'href="/library/?page=2"')
        second = self.client.get("/library/", {"page": "2"})
        self.assertEqual(len(second.context["page"].rows), 10)
        self.assertContains(second, "51–60 of 60")
        self.assertContains(
            second, 'href="/library/"'
        )  # back to page 1 carries no page

    def test_a_page_past_the_end_is_the_last_page(self) -> None:
        self.assertEqual(
            len(self.client.get("/library/", {"page": "9"}).context["page"].rows), 10
        )

    def test_the_queries_do_not_grow_with_the_rows(self) -> None:
        # count, rows, teachers, sefarim, programs: whether 10 or 50 rows are shown
        with self.assertNumQueries(5):
            self.client.get("/library/")
        with self.assertNumQueries(5):
            self.client.get("/library/", {"page": "2"})

    def test_a_teacher_filter_adds_one_query(self) -> None:
        with self.assertNumQueries(6):
            self.client.get("/library/", {"teacher": "rabbi-ikey-tawil"})


class LibraryStylesheetTests(SimpleTestCase):
    def test_the_chips_and_pager_are_not_painted_like_materializes_red_nav_bar(
        self,
    ) -> None:
        # found in the visual QA pass: <nav> is a red 56 px bar in Materialize, so
        # the program chips sat on a red band and spilled out of it on a phone
        css = (Path(__file__).parent / "static/web/css/library.css").read_text()
        rule = css[css.index(".library-page nav {") :].split("}")[0]
        for declaration in ("background: none", "height: auto", "box-shadow: none"):
            self.assertIn(declaration, rule)
