"""The Parasha Plus sefer page: the parasha each class is on, and the dock titles."""

from unittest import mock

from django.test import TestCase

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
