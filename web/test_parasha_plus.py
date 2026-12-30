"""The Parasha Plus sefer page: the parasha each class is on, and the dock titles."""

from unittest import mock

from django.test import TestCase

from tssite.catalog.api import parasha_plus
from tssite.core.files import cdn_url
from tssite.library.api import BookGroup, Series
from tssite.testing import make_recording

PAGE = "/parasha-plus-study/sefarim/haftara/shemot/"


def _cdn(field: object) -> str:
    return cdn_url(str(field))


@mock.patch("web.views.parasha_plus.file_url", side_effect=_cdn)
@mock.patch("web.views.parasha.file_url", side_effect=_cdn)
class ParashaPlusNamesTests(TestCase):
    def setUp(self) -> None:
        for slug, title in (("shemot", "Shemot"), ("vaera", "Vaera")):
            make_recording(
                division="torah",
                section="shemot",
                section_title="Shemot",
                unit=slug,
                unit_title=title,
                part="1",
                audio=f"archives/torah/{slug}-1.mp3",
            )
        make_recording(
            division="parasha",
            segment="haftara",
            section="shemot",
            section_title="Shemot",
            unit="shemot",
            unit_title="Shemot",
            audio="archives/parasha/haftara/haftara-shemot-shemot.mp3",
        )
        # The class's topic was stored as the unit's title.
        make_recording(
            division="parasha",
            segment="haftara",
            section="shemot",
            section_title="Shemot",
            unit="vaera",
            unit_title="Divine Debut and Deja Vu",
            audio="archives/parasha/haftara/haftara-shemot-vaera.mp3",
        )
        # A festival class sits among the parashot but is not one.
        make_recording(
            division="parasha",
            segment="haftara",
            section="shemot",
            section_title="Shemot",
            unit="tisha-bav",
            unit_title="Tisha b'Av",
            audio="archives/parasha/haftara/haftara-tisha-bav.mp3",
        )
        # Listed but never recorded
        self.unrecorded = make_recording(
            division="parasha",
            segment="haftara",
            section="shemot",
            section_title="Shemot",
            unit="ki-tisa",
            unit_title="Ki Tisa",
        )
        BookGroup.objects.filter(slug="haftara").update(title="Haftara")
        Series.objects.filter(slug="first").update(title="First")

    def test_a_class_is_named_by_its_parasha(self, *_: mock.MagicMock) -> None:
        response = self.client.get(PAGE)
        self.assertContains(response, "<span>Parashat Vaera: First Round</span>")
        self.assertContains(response, "<h5>Parashat Vaera</h5>")
        self.assertNotContains(response, "Divine Debut")

    def test_a_festival_is_not_called_a_parasha(self, *_: mock.MagicMock) -> None:
        response = self.client.get(PAGE)
        self.assertContains(response, "<span>Tisha b&#x27;Av: First Round</span>")
        self.assertNotContains(response, "Parashat Tisha")

    def test_the_dock_title_is_the_class(self, *_: mock.MagicMock) -> None:
        response = self.client.get(PAGE)
        self.assertContains(response, 'data-title="Haftara: Parashat Shemot"')
        self.assertContains(response, 'data-title="Haftara: Parashat Vaera"')
        self.assertContains(response, 'data-title="Haftara: Tisha b&#x27;Av"')
        self.assertNotContains(response, 'data-title="Haftara: Sefer Shemot"')

    def test_parasha_study_dock_title_names_the_parasha(
        self, *_: mock.MagicMock
    ) -> None:
        response = self.client.get("/parasha-study/perakim/shemot/vaera/")
        self.assertContains(response, 'data-title="Parashat Vaera, Part 1"')

    def test_a_class_with_nothing_to_play_is_left_out(self, *_: mock.MagicMock) -> None:
        response = self.client.get(PAGE)
        self.assertNotContains(response, "Ki Tisa")
        self.assertNotContains(response, "No recording yet")
        self.assertEqual(
            [lesson.unit for lesson in parasha_plus.plus_records("haftara", "shemot")],
            ["shemot", "vaera", "tisha-bav"],
        )

    def test_a_video_alone_is_enough(self, *_: mock.MagicMock) -> None:
        self.unrecorded.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.unrecorded.save()
        self.assertContains(self.client.get(PAGE), "<span>Ki Tisa: First Round</span>")

    def test_a_sefer_with_nothing_to_play_is_not_found(
        self, *_: mock.MagicMock
    ) -> None:
        make_recording(
            division="parasha",
            segment="haftara",
            section="vayikra",
            section_title="Vayikra",
            unit="tzav",
            unit_title="Tzav",
        )
        response = self.client.get("/parasha-plus-study/sefarim/haftara/vayikra/")
        self.assertEqual(response.status_code, 404)

    def test_this_weeks_tracks_need_a_playable_class(self, *_: mock.MagicMock) -> None:
        self.assertEqual(
            parasha_plus.week_tracks("shemot", "vaera"), [("haftara", "Haftara")]
        )
        self.assertEqual(parasha_plus.week_tracks("shemot", "ki-tisa"), [])
