"""Spec 65 (Track E 03): quick insights per perek and the teachers' anthology.
Off until D-10 and D-30 (INSIGHTS_ANTHOLOGY_ENABLED)."""

from django.test import TestCase, override_settings

from tssite.content.api import Insight, Status, two_sentences
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

PAGE = "/tanach-study/perakim/shofetim/6/"


def teacher(first: str, last: str, tradition: str = "") -> Teacher:
    return Teacher.objects.create(
        title="Rabbi",
        fname=first,
        lname=last,
        short_bio="",
        long_bio="",
        tradition=tradition,
    )


@override_settings(INSIGHTS_ANTHOLOGY_ENABLED=True, **CDN_STORAGE)
class AnthologyTests(TestCase):
    def setUp(self) -> None:
        self.dweck = teacher("Ezra", "Dweck", Teacher.Tradition.SEPHARDIC)
        self.other = teacher("Moshe", "Levi", Teacher.Tradition.ASHKENAZIC)
        self.recording = make_recording(
            section="shofetim",
            section_title="Shofetim",
            unit="6",
            teacher=self.dweck,
            audio="archives/shofetim-6.mp3",
        )
        self.unit = self.recording.part.unit

    def insight(self, **fields: object) -> Insight:
        values: dict[str, object] = {
            "unit": self.unit,
            "body": "Why a winepress? Gidon hides his wheat where no one looks.",
            "status": Status.PUBLISHED,
        }
        values.update(fields)
        return Insight.objects.create(**values)

    def test_off_shows_nothing(self) -> None:
        self.insight(teacher=self.dweck, verse_start=11)
        with override_settings(INSIGHTS_ANTHOLOGY_ENABLED=False):
            response = self.client.get(PAGE)
        self.assertNotContains(response, "Why a winepress?")
        self.assertNotContains(response, "anthology.js")

    def test_published_insights_show_on_their_pesukim_with_credit(self) -> None:
        self.insight(
            teacher=self.dweck,
            verse_start=11,
            recording=self.recording,
            at_seconds=754,
        )
        self.insight(
            teacher=self.dweck,
            verse_start=12,
            body="A draft nobody sees.",
            status=Status.DRAFT,
        )
        self.insight(
            kind=Insight.Kind.STRUCTURE,
            teacher=self.dweck,
            body="The perek moves from oppression to the call.",
        )
        response = self.client.get(PAGE)
        self.assertContains(response, 'data-verse-start="11" data-verse-end="11"')
        self.assertContains(response, "Why a winepress?")
        self.assertContains(response, "Rabbi Ezra Dweck")
        self.assertContains(response, 'data-at="754"')
        self.assertContains(response, "Quick insights")
        self.assertContains(response, "The perek moves from oppression")
        self.assertNotContains(response, "A draft nobody sees.")
        self.assertContains(response, "anthology.js")
        self.assertIn("public", response["Cache-Control"])

    def test_an_outside_link_insight_shows_only_the_excerpt_and_link(self) -> None:
        long = (
            "First sentence of the article. Second sentence here. Third sentence "
            "that must not show. Fourth."
        )
        self.insight(
            outside_teacher_name="R. Alex Israel",
            verse_start=11,
            body=long,
            source_url="https://alexisrael.org/shoftim-6",
            permission=Insight.Permission.LINK,
        )
        response = self.client.get(PAGE)
        self.assertContains(
            response, "First sentence of the article. Second sentence here."
        )
        self.assertNotContains(response, "Third sentence")
        self.assertContains(response, 'href="https://alexisrael.org/shoftim-6"')

    def test_outside_with_no_permission_or_no_link_is_hidden(self) -> None:
        self.insight(
            outside_teacher_name="Hidden One",
            verse_start=11,
            source_url="https://example.org/a",
            permission=Insight.Permission.NONE,
        )
        self.insight(
            outside_teacher_name="No Link",
            verse_start=11,
            permission=Insight.Permission.FULL,
        )
        response = self.client.get(PAGE)
        self.assertNotContains(response, "Hidden One")
        self.assertNotContains(response, "No Link")

    def test_full_permission_shows_the_whole_text(self) -> None:
        self.insight(
            outside_teacher_name="R. Full",
            verse_start=11,
            body="One. Two. Three.",
            source_url="https://example.org/full",
            permission=Insight.Permission.FULL,
        )
        self.assertContains(self.client.get(PAGE), "One. Two. Three.")

    def test_tanach_study_then_sephardic_teachers_first(self) -> None:
        self.insight(
            outside_teacher_name="Ashkenazi Outside",
            verse_start=11,
            source_url="https://example.org/1",
            outside_tradition="ashkenazic",
            sort=0,
        )
        self.insight(
            outside_teacher_name="Sephardi Outside",
            verse_start=11,
            source_url="https://example.org/2",
            outside_tradition="sephardic",
            sort=5,
        )
        self.insight(teacher=self.other, verse_start=11, body="Ours, Ashkenazi.")
        self.insight(teacher=self.dweck, verse_start=11, body="Ours, Sephardi.")
        content = self.client.get(PAGE).content.decode()
        order = [
            content.index(name)
            for name in (
                "Ours, Sephardi.",
                "Ours, Ashkenazi.",
                "Sephardi Outside",
                "Ashkenazi Outside",
            )
        ]
        self.assertEqual(order, sorted(order))

    def test_two_sentences(self) -> None:
        self.assertEqual(two_sentences("א. ב. ג."), "א. ב.")
        self.assertEqual(two_sentences("One only"), "One only")

    def test_make_an_insight_from_a_class_moment(self) -> None:
        from django.contrib.auth.models import User

        staff = User.objects.create_superuser("staff", "s@example.com", "x")
        self.client.force_login(staff)
        response = self.client.get(
            f"/admin/tssite/insight/add/?recording={self.recording.id}&at_seconds=754&unit={self.unit.id}"
        )
        self.assertContains(response, 'value="754"')
