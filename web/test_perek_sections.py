from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.utils.safestring import mark_safe

from tssite.catalog.api import catalog
from tssite.library.api import summaries
from tssite.media.api import Recording, TeamimReading
from tssite.people.api import Teacher
from tssite.testing import make_recording
from web.views.perek_sections import (
    FurtherReading,
    perek_teachers,
    perek_videos,
)

PAGE = "/tanach-study/perakim/yehoshua/2/"
VIDEO = "https://www.youtube.com/embed/dQw4w9WgXcQ"
NOCOOKIE = "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
EMBED = f"{NOCOOKIE}?enablejsapi=1"


def teacher(fname: str, lname: str, image: str | None = None) -> Teacher:
    return Teacher.objects.create(
        title="Rabbi",
        fname=fname,
        lname=lname,
        short_bio=f"{fname} teaches Tanach.",
        long_bio="",
        image_url=image,
    )


class PerekTeachersTests(TestCase):
    def setUp(self) -> None:
        self.cohen = teacher("David", "Cohen", "https://cdn.example/cohen.jpg")
        self.levi = teacher("Moshe", "Levi")
        self.reader = teacher("Shelomo", "Levy")

    def test_one_part_teacher_and_reader(self) -> None:
        recording = make_recording(unit="2", teacher=self.cohen)
        TeamimReading.objects.create(recording=recording, reader=self.reader)
        people = perek_teachers(catalog.nach_perek_records("yehoshua", "2"))
        self.assertEqual([p.roles for p in people], [("Class",), ("Te'amim reading",)])
        self.assertEqual(people[0].url, "/teachers/rabbi-david-cohen/")
        self.assertEqual(people[0].image, "https://cdn.example/cohen.jpg")
        # A reader with no class of their own has no Teachers page to link to
        self.assertIsNone(people[1].url)

    def test_reader_who_also_teaches_is_linked_once(self) -> None:
        recording = make_recording(unit="2", teacher=self.cohen)
        TeamimReading.objects.create(recording=recording, reader=self.cohen)
        people = perek_teachers(catalog.nach_perek_records("yehoshua", "2"))
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0].roles, ("Class", "Te'amim reading"))
        self.assertEqual(people[0].url, "/teachers/rabbi-david-cohen/")

    def test_parts_name_the_part_and_a_teacher_is_listed_once(self) -> None:
        make_recording(unit="2", part="a", teacher=self.cohen)
        make_recording(unit="2", part="b", teacher=self.levi)
        make_recording(unit="2", part="c", teacher=self.cohen)
        people = perek_teachers(catalog.nach_perek_records("yehoshua", "2"))
        self.assertEqual(
            [(p.name, p.roles) for p in people],
            [
                ("Rabbi David Cohen", ("Class, Part A", "Class, Part C")),
                ("Rabbi Moshe Levi", ("Class, Part B",)),
            ],
        )

    def test_no_teacher(self) -> None:
        make_recording(unit="2")
        self.assertEqual(
            perek_teachers(catalog.nach_perek_records("yehoshua", "2")), []
        )


class PerekVideosTests(TestCase):
    def videos(self, *urls: str | None) -> list[tuple[str | None, str]]:
        for i, url in enumerate(urls):
            recording = make_recording(unit="2", part=chr(ord("a") + i))
            Recording.objects.filter(pk=recording.pk).update(video_url=url)
        lessons = catalog.nach_perek_records("yehoshua", "2")
        return [(v.embed_url, v.watch_url) for v in perek_videos(lessons, "Perek 2")]

    def test_youtube_links_embed(self) -> None:
        self.assertEqual(
            self.videos("https://youtu.be/dQw4w9WgXcQ"),
            [(EMBED, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")],
        )

    def test_other_https_links_are_links_only(self) -> None:
        self.assertEqual(
            self.videos("https://vimeo.com/1234"), [(None, "https://vimeo.com/1234")]
        )

    def test_empty_unsafe_and_repeated_addresses_are_dropped(self) -> None:
        self.assertEqual(
            self.videos(None, "", "javascript:alert(1)", VIDEO, VIDEO),
            [(EMBED, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")],
        )

    def test_title_names_the_part(self) -> None:
        recording = make_recording(unit="2", part="b")
        Recording.objects.filter(pk=recording.pk).update(video_url=VIDEO)
        lessons = catalog.nach_perek_records("yehoshua", "2")
        self.assertEqual(perek_videos(lessons, "Perek 2")[0].title, "Perek 2, Part B")


class PerekPageSectionsTests(TestCase):
    def setUp(self) -> None:
        self.cohen = teacher("David", "Cohen")
        self.recording = make_recording(unit="2", teacher=self.cohen)

    def test_teachers_section_links_the_teacher(self) -> None:
        response = self.client.get(PAGE)
        self.assertContains(response, 'class="perek-teachers"')
        self.assertContains(response, '<a href="/teachers/rabbi-david-cohen/">')

    def test_empty_sections_draw_nothing(self) -> None:
        response = self.client.get(PAGE)
        for marker in (
            'id="watch"',
            'data-view="watch"',
            "data-perek-summary",
            'id="further"',
            "<iframe",
        ):
            self.assertNotContains(response, marker)
        # The notes slot is there for a script to fill, and hidden
        self.assertContains(response, "data-perek-notes hidden")

    def test_video_adds_a_watch_tab_and_panel(self) -> None:
        Recording.objects.filter(pk=self.recording.pk).update(video_url=VIDEO)
        response = self.client.get(PAGE)
        self.assertContains(response, 'data-view="watch"')
        self.assertContains(response, 'id="watch"')
        self.assertContains(response, f'src="{EMBED}"')
        self.assertContains(response, "media-exclusive.js")
        self.assertContains(response, 'loading="lazy"')
        self.assertNotContains(response, "autoplay")

    def test_video_is_in_the_rail_which_opens_on_listen(self) -> None:
        Recording.objects.filter(pk=self.recording.pk).update(video_url=VIDEO)
        html = self.client.get(PAGE).content.decode()
        rail = html[html.index('<aside id="listen"') : html.index("</aside>")]
        self.assertIn('data-rail-view="listen"', rail)
        self.assertIn(
            'id="rail-tab-listen" aria-controls="listen-classes" aria-selected="true"',
            rail,
        )
        self.assertIn("data-rail-tabs", rail)
        self.assertIn('id="watch"', rail)
        self.assertIn('class="perek-teachers"', rail)
        # Watch comes before the classes, and the teachers after them
        self.assertLess(rail.index('id="watch"'), rail.index('id="listen-classes"'))
        self.assertLess(rail.index('id="listen-classes"'), rail.index("perek-teachers"))

    def test_rail_without_a_video_has_no_switch(self) -> None:
        html = self.client.get(PAGE).content.decode()
        self.assertNotIn("data-rail-tabs", html)
        self.assertNotIn("data-rail-view", html)


class PerekSlotTemplateTests(TestCase):
    """The summary and further-reading slots, given content."""

    def test_summary_shows_its_paragraphs_and_source(self) -> None:
        html = render_to_string(
            "web/tanach/perek/summary.html",
            {
                "summaries": [
                    summaries.SummaryView(
                        language="en",
                        direction="ltr",
                        title=None,
                        lead=[
                            mark_safe("Yehoshua sends spies."),
                            mark_safe("Rachav hides them."),
                        ],
                        more=[],
                        posted_on=None,
                        source_url="https://example.org/summary",
                    )
                ]
            },
        )
        self.assertIn("<p>Rachav hides them.</p>", html)
        self.assertIn('href="https://example.org/summary"', html)

    def test_further_reading_lists_links(self) -> None:
        html = render_to_string(
            "web/tanach/perek/further.html",
            {
                "further_reading": [
                    FurtherReading(
                        title="On the spies",
                        url="https://example.org/spies",
                        synopsis="Why two spies, not twelve.",
                    )
                ]
            },
        )
        self.assertIn('href="https://example.org/spies"', html)
        self.assertIn("Why two spies, not twelve.", html)

    def test_slots_without_content_are_empty(self) -> None:
        for name, key in (
            ("summary", "summaries"),
            ("further", "further_reading"),
            ("teachers", "teachers"),
        ):
            html = render_to_string(f"web/tanach/perek/{name}.html", {key: []})
            self.assertEqual(html.strip(), "", name)
        for name in ("watch", "rail_media_tabs"):
            html = render_to_string(f"web/partials/{name}.html", {"videos": []})
            self.assertEqual(html.strip(), "", name)


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class MishnaAndDafWatchTests(TestCase):
    """The mishna perek and daf pages share the perek page's Listen/Read/Watch."""

    MISHNA = "/mishna-study/perek/zeraim/berachot/1/"
    DAF = "/talmud-study/dapim/moed/shabbat/5/"

    def setUp(self) -> None:
        self.cohen = teacher("David", "Cohen")
        self.mishna = make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            unit="1",
            part="1",
            teacher=self.cohen,
            audio="a.mp3",
        )
        self.mishna.part.name = "Mishna"
        self.mishna.part.save()
        make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            unit="1",
            part="2",
            audio="b.mp3",
        )
        self.daf = make_recording(
            division="talmud", segment="moed", section="shabbat", unit="5"
        )

    def test_pages_without_a_video_have_listen_and_read_only(self) -> None:
        for url in (self.MISHNA, self.DAF):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'data-view="listen"')
                self.assertContains(response, 'data-view="read"')
                for marker in ('data-view="watch"', 'id="watch"', "<iframe"):
                    self.assertNotContains(response, marker)

    def test_a_video_adds_watch_in_a_rail_that_opens_on_listen(self) -> None:
        for recording, url, title in (
            (self.mishna, self.MISHNA, "Mishna 1 &middot; Rabbi David Cohen"),
            (self.daf, self.DAF, "Daf 5"),
        ):
            with self.subTest(url=url):
                Recording.objects.filter(pk=recording.pk).update(video_url=VIDEO)
                html = self.client.get(url).content.decode()
                self.assertIn('id="tab-watch"', html)
                self.assertIn(f'src="{EMBED}"', html)
                self.assertIn(title, html)
                self.assertIn("media-exclusive.js", html)
                self.assertIn("perek.js", html)
                self.assertNotIn("autoplay", html)
                rail = html[html.index('<aside id="listen"') : html.index("</aside>")]
                self.assertIn('data-rail-view="listen"', rail)
                self.assertIn('id="watch"', rail)

    def test_mishna_rail_keeps_the_mishna_picker(self) -> None:
        html = self.client.get(self.MISHNA).content.decode()
        rail = html[html.index('<aside id="listen"') : html.index("</aside>")]
        self.assertEqual(rail.count('data-action="select-part"'), 2)
        self.assertEqual(rail.count("<audio"), 2)
        # The old per-mishna Audio/Video switch is gone; Watch replaces it
        self.assertNotIn('data-action="select-media"', html)

    def test_daf_read_links_to_sefaria(self) -> None:
        html = self.client.get(self.DAF).content.decode()
        read = html[html.index('<section id="read"') : html.index("</section>")]
        self.assertIn("sefaria.org", read)

    def test_mishna_videos_follow_the_picked_mishna(self) -> None:
        Recording.objects.filter(pk=self.mishna.pk).update(video_url=VIDEO)
        html = self.client.get(self.MISHNA).content.decode()
        self.assertIn('<figure class="perek-video" data-part="0">', html)
        # The second mishna has no video: picking it says so, under Watch
        self.assertIn('class="perek-video-none" data-part="1" hidden', html)
        picked = self.client.get(self.MISHNA + "?part=2").content.decode()
        self.assertIn('<figure class="perek-video" data-part="0" hidden>', picked)
        self.assertIn('class="perek-video-none" data-part="1">', picked)
        # The picker comes before the Listen / Watch switch, so it picks both
        rail = picked[picked.index('<aside id="listen"') :]
        self.assertLess(
            rail.index('data-action="select-part"'), rail.index("data-rail-tabs")
        )
