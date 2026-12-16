import datetime
from unittest import mock

from django.http import HttpResponse
from django.test import Client, TestCase

from tssite.core.files import cdn_url
from tssite.testing import make_recording
from web.schemas import haftarot


class HaftarotDataTests(TestCase):
    def test_the_file_parses_and_covers_its_range(self) -> None:
        data = haftarot()
        assert data.source.name == "Sefaria"
        assert data.first <= min(data.shabbatot)
        assert data.last == max(data.shabbatot)
        for day in data.shabbatot:
            assert datetime.date.fromisoformat(day).weekday() == 5, day

    def test_the_traditions_differ_where_sefaria_says_so(self) -> None:
        row = haftarot().shabbatot["2026-11-21"]
        assert row.ashkenazi == "Hosea 12:13-14:10"
        assert row.sephardic == "Hosea 11:7-12:12"


def _get(client: Client, path: str) -> HttpResponse:
    with (
        mock.patch(
            "web.views.this_week._today", return_value=datetime.date(2026, 11, 18)
        ),
        mock.patch(
            "web.views.this_week.file_url", side_effect=lambda f: cdn_url(str(f))
        ),
    ):
        response: HttpResponse = client.get(path)  # type: ignore[assignment]  # the test client's response subclass
        return response


class ThisWeekTests(TestCase):
    def setUp(self) -> None:
        make_recording(
            division="torah",
            section="bereshit",
            unit="vayetze",
            part="1",
            audio="archives/x.mp3",
        )

    def test_default_is_sephardic(self) -> None:
        response = _get(self.client, "/this-week/")
        self.assertContains(response, "Hosea 11:7-12:12")
        self.assertContains(response, "The other tradition reads Hosea 12:13-14:10")
        self.assertContains(
            response, 'src="https://cdn.tanachstudy.com/archives/x.mp3"'
        )

    def test_ashkenazi_has_its_own_address(self) -> None:
        response = _get(self.client, "/this-week/ashkenazi/")
        self.assertContains(response, "Hosea 12:13-14:10")
        self.assertContains(response, 'href="/this-week/"')

    def test_other_traditions_are_not_found(self) -> None:
        assert self.client.get("/this-week/chabad/").status_code == 404

    def test_both_pages_are_cacheable(self) -> None:
        for path in ("/this-week/", "/this-week/ashkenazi/"):
            response = _get(self.client, path)
            assert "s-maxage" in response["Cache-Control"]
