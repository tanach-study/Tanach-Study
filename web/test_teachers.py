"""Spec 29: teacher pages: bios, what they teach here, their own links, and the
teachers on a perek."""

from django.test import TestCase, override_settings

from tssite.catalog.api import teachers
from tssite.content.api import ExternalLink, ExternalResource, Status
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording


def teacher(first: str, last: str, tradition: str = "", **fields: str) -> Teacher:
    return Teacher.objects.create(
        title="Rabbi",
        fname=first,
        lname=last,
        short_bio=fields.pop("short_bio", ""),
        long_bio=fields.pop("long_bio", ""),
        tradition=tradition,
        **fields,
    )


class TeacherPageTests(TestCase):
    def setUp(self) -> None:
        self.alex = teacher(
            "Alex",
            "Israel",
            Teacher.Tradition.ASHKENAZIC,
            short_bio="Teaches Nach.",
            long_bio="Rabbi Alex Israel teaches at Yeshivat Eretz HaTzvi.",
            podcast_url="https://www.alexisrael.org/podcast",
            youtube_url="https://www.youtube.com/@alexisrael",
        )
        for unit in ("1", "2", "3"):
            make_recording(
                section="shofetim",
                section_title="Shofetim",
                unit=unit,
                teacher=self.alex,
            )
        make_recording(section="yehoshua", unit="1", teacher=self.alex)
        make_recording(
            division="ketuvim",
            section="tehillim",
            section_title="Tehillim",
            unit="23",
            teacher=self.alex,
        )
        make_recording(
            division="mishna",
            segment="moed",
            section="berakhot",
            section_title="Berakhot",
            unit="1",
            part="1",
            teacher=self.alex,
        )
        make_recording(
            division="mishna",
            segment="moed",
            section="berakhot",
            section_title="Berakhot",
            unit="1",
            part="2",
            teacher=self.alex,
        )

    def page(self, slug: str = "rabbi-alex-israel") -> str:
        response = self.client.get(f"/teachers/{slug}/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_three_programs_three_groups_with_counts(self) -> None:
        groups = teachers.sefarim_taught(self.alex)
        self.assertEqual(
            [(g.program, g.classes) for g in groups],
            [("tanach", 4), ("tehillim", 1), ("mishna", 2)],
        )
        self.assertEqual(
            [(s.slug, s.classes) for s in groups[0].sefarim],
            [("shofetim", 3), ("yehoshua", 1)],
        )
        html = self.page()
        self.assertEqual(html.count('class="taught-group"'), 3)
        self.assertIn("7 classes", html)
        self.assertIn(
            "/library/?teacher=rabbi-alex-israel&amp;sefer=shofetim&amp;program=tanach",
            html,
        )
        self.assertIn("יהושע", html)
        self.assertIn("תהילים", html)

    def test_the_two_rows_of_one_person_count_together(self) -> None:
        second = teacher("Alex", "Israel")
        make_recording(
            section="shofetim", section_title="Shofetim", unit="9", teacher=second
        )
        groups = teachers.sefarim_taught(self.alex)
        self.assertEqual(groups[0].classes, 5)

    def test_introductions_and_testing_classes_are_not_counted(self) -> None:
        make_recording(section="shofetim", unit="0", teacher=self.alex)
        self.assertEqual(teachers.sefarim_taught(self.alex)[0].classes, 4)

    def test_only_filled_in_links_show_and_they_open_safely(self) -> None:
        html = self.page()
        self.assertIn(
            'href="https://www.alexisrael.org/podcast" target="_blank" rel="noopener">Podcast',
            html,
        )
        self.assertIn(">YouTube<", html)
        self.assertNotIn(">Articles<", html)
        self.assertNotIn(">Website<", html)

    def test_an_empty_profile_shows_no_empty_headings(self) -> None:
        bare = teacher("Ikey", "Tawil", Teacher.Tradition.SEPHARDIC)
        make_recording(
            section="ruth",
            section_title="Ruth",
            division="ketuvim",
            unit="1",
            teacher=bare,
        )
        html = self.page("rabbi-ikey-tawil")
        self.assertNotIn("<i></i>", html)
        self.assertNotIn("teacher-links", html)
        self.assertNotIn("Lorem", html)
        self.assertIn("What Rabbi Ikey Tawil teaches here", html)
        self.assertIn("teacher-avatar-page", html)
        self.assertIn(">IT<", html)
        self.assertNotIn('alt="Rabbi Ikey Tawil"', html)

    def test_a_teacher_with_no_classes_has_no_teaches_section(self) -> None:
        # a teacher page needs a class to exist at all, so check the helper
        idle = teacher("Dan", "Idle")
        self.assertEqual(teachers.sefarim_taught(idle), [])

    def test_hebrew_bios_read_right_to_left(self) -> None:
        Teacher.objects.filter(pk=self.alex.pk).update(
            long_bio="הרב אלכס ישראל מלמד נביא"
        )
        self.assertIn('<p dir="auto" class="teacher-bio">הרב אלכס ישראל', self.page())

    def test_the_list_puts_sephardic_teachers_first(self) -> None:
        ikey = teacher("Ikey", "Tawil", Teacher.Tradition.SEPHARDIC)
        make_recording(section="ruth", division="ketuvim", unit="1", teacher=ikey)
        zed = teacher("Zed", "Zimmer")
        make_recording(section="ruth", division="ketuvim", unit="2", teacher=zed)
        body = self.client.get("/teachers/").content.decode()
        order = [body.index(n) for n in ("Ikey Tawil", "Zed Zimmer", "Alex Israel")]
        self.assertEqual(
            order, sorted(order)
        )  # Sephardic, then not set, then Ashkenazic


@override_settings(**CDN_STORAGE)
class TeachersOnAPerekTests(TestCase):
    def setUp(self) -> None:
        self.alex = teacher("Alex", "Israel", Teacher.Tradition.ASHKENAZIC)
        self.ikey = teacher("Ikey", "Tawil", Teacher.Tradition.SEPHARDIC)
        self.first = make_recording(unit="1", teacher=self.alex, audio="a/1.mp3")
        self.second = make_recording(
            unit="1", teacher=self.ikey, series="second", audio="a/2.mp3"
        )
        self.unit = self.first.part.unit
        self.herzog = ExternalResource.objects.create(
            key="herzog",
            name="Herzog College",
            kind=ExternalResource.Kind.TEACHER,
            credit="Herzog College",
        )

    def link(self, **fields: object) -> ExternalLink:
        values: dict[str, object] = {
            "resource": self.herzog,
            "unit": self.unit,
            "url": "https://example.org/josh1",
            "title": "Dr. Yael Ziegler on Joshua 1",
            "synopsis": "Why does Joshua need to be told three times?",
            "status": Status.PUBLISHED,
        }
        values.update(fields)
        return ExternalLink.objects.create(**values)

    def test_sephardic_teachers_come_first_on_the_perek(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        body = response.content.decode()
        self.assertLess(
            body.index("/teachers/rabbi-ikey-tawil/"),
            body.index("/teachers/rabbi-alex-israel/"),
        )
        self.assertContains(response, 'href="/teachers/rabbi-ikey-tawil/"')

    def test_outside_teachers_are_off_until_the_decision(self) -> None:
        self.link()
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/yehoshua/1/"), "outside-teachers"
        )

    @override_settings(OUTSIDE_TEACHERS_ENABLED=True)
    def test_outside_teachers_when_switched_on(self) -> None:
        self.link()
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "Other teachers on this perek")
        self.assertContains(
            response, 'href="https://example.org/josh1" target="_blank" rel="noopener"'
        )
        self.assertContains(response, "Why does Joshua need to be told three times?")
        self.assertContains(response, "Herzog College")

    @override_settings(OUTSIDE_TEACHERS_ENABLED=True)
    def test_only_published_permitted_links_with_a_synopsis(self) -> None:
        self.link(status=Status.DRAFT, url="https://example.org/draft")
        self.link(synopsis="", url="https://example.org/nosynopsis")
        other = ExternalResource.objects.create(key="tool", name="A tool", kind="tool")
        self.link(resource=other, url="https://example.org/tool")
        blocked = ExternalResource.objects.create(
            key="blocked", name="No", kind="teacher", permission="none"
        )
        self.link(resource=blocked, url="https://example.org/blocked")
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/yehoshua/1/"), "outside-teachers"
        )


class TeacherAvatarTests(TestCase):
    def test_a_teacher_with_no_photo_gets_initials_not_alt_text(self) -> None:
        host = teacher("Abie", "Shomer")  # no image_url
        make_recording(section="ruth", division="ketuvim", unit="1", teacher=host)
        listed = self.client.get("/teachers/").content.decode()
        self.assertIn('class="teacher-avatar', listed)
        self.assertIn(">AS<", listed)
        card = listed.split("card-image")[1].split("</div>")[0]
        self.assertNotIn("<img", card)
        self.assertNotIn("Profile of", listed)
        page = self.client.get("/teachers/rabbi-abie-shomer/").content.decode()
        self.assertIn("teacher-avatar-page", page)
        self.assertIn(">AS<", page)
        self.assertNotIn('alt="Rabbi Abie Shomer"', page)

    def test_a_teacher_with_a_photo_is_still_shown_as_an_image(self) -> None:
        host = teacher(
            "Alex",
            "Israel",
            image_url="https://cdn.example.com/teachers/alex.jpg",
        )
        make_recording(section="ruth", division="ketuvim", unit="1", teacher=host)
        listed = self.client.get("/teachers/").content.decode()
        self.assertIn('src="https://cdn.example.com/teachers/alex.jpg"', listed)
        self.assertNotIn("teacher-avatar", listed)
