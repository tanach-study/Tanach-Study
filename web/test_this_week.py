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
        assert data.source.name == "Hebcal"
        assert data.first <= min(data.shabbatot)
        assert data.last == max(data.shabbatot)
        for day in data.shabbatot:
            assert datetime.date.fromisoformat(day).weekday() == 5, day

    def test_the_traditions_differ_where_sefaria_says_so(self) -> None:
        row = haftarot().shabbatot["2026-11-21"]
        assert row.ashkenazi == "Hosea 12:13-14:10"
        assert row.sephardic == "Hosea 11:7-12:12"
        assert row.chabad == "Hosea 12:13-14:10"

    def test_special_shabbatot_and_doubles_are_exact(self) -> None:
        shabbatot = haftarot().shabbatot
        assert shabbatot["2026-12-12"].ashkenazi == "I Kings 7:40-50"  # Chanukah
        assert shabbatot["2027-03-06"].ashkenazi == "II Kings 12:1-17"  # Shekalim
        assert shabbatot["2027-03-20"].ashkenazi == "I Samuel 15:2-34"  # Zachor
        assert shabbatot["2026-03-14"].name == "Vayakhel-Pekudei"
        # a double parasha that is also Shabbat HaChodesh
        assert shabbatot["2026-03-14"].ashkenazi == "Ezekiel 45:16-46:18"
        assert shabbatot["2026-03-14"].sephardic == "Ezekiel 45:18-46:15"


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

    def test_the_dock_title_names_the_parasha_and_part(self) -> None:
        self.assertContains(
            _get(self.client, "/this-week/"), 'data-title="Parashat vayetze, Part 1"'
        )

    def test_default_is_sephardic(self) -> None:
        response = _get(self.client, "/this-week/")
        self.assertContains(response, "Hosea 11:7-12:12")
        self.assertContains(response, "Ashkenazi reads Hosea 12:13-14:10")
        self.assertContains(
            response, 'src="https://cdn.tanachstudy.com/archives/x.mp3"'
        )
        self.assertContains(
            response, 'rel="canonical" href="http://testserver/this-week/"'
        )

    def test_ashkenazi_by_query_parameter(self) -> None:
        response = _get(self.client, "/this-week/?tradition=ashkenazi")
        self.assertContains(response, "<b>Hosea 12:13-14:10</b>")
        self.assertContains(response, 'href="/this-week/"')
        self.assertContains(response, 'tradition=ashkenazi"')

    def test_chabad_by_query_parameter(self) -> None:
        response = _get(self.client, "/this-week/?tradition=chabad")
        self.assertContains(
            response,
            'rel="canonical" href="http://testserver/this-week/?tradition=chabad"',
        )

    def test_an_unknown_tradition_renders_the_default(self) -> None:
        for path in (
            "/this-week/?tradition=bogus",
            "/this-week/?tradition=",
            "/this-week/?utm=1",
        ):
            response = _get(self.client, path)
            assert response.status_code == 200, path
            self.assertContains(response, "<b>Hosea 11:7-12:12</b>")
            self.assertContains(
                response, 'rel="canonical" href="http://testserver/this-week/"'
            )

    def test_pages_are_cacheable_and_do_not_vary(self) -> None:
        for path in ("/this-week/", "/this-week/?tradition=chabad"):
            response = _get(self.client, path)
            assert "s-maxage" in response["Cache-Control"]
            assert "Cookie" not in response.get("Vary", "")
            assert "Set-Cookie" not in response
