import datetime
from unittest import mock

from django.test import TestCase

from tssite.core.files import cdn_url
from tssite.testing import make_recording
from web.schemas import haftarot


class ThisWeekTests(TestCase):
    def test_every_haftara_key_is_a_parasha_or_double(self) -> None:
        from tssite.schedules.api import PARASHOT

        slugs = {slug for _, slug in PARASHOT}
        for key in haftarot().haftarot:
            assert set(key.split("+")) <= slugs, key

    def test_shows_parasha_haftara_and_classes(self) -> None:
        make_recording(
            division="torah",
            section="shemot",
            unit="beshalah",
            part="1",
            audio="archives/x.mp3",
        )
        # CI has no S3 bucket configured, so the storage backend cannot build a URL
        with (
            mock.patch(
                "web.views.this_week._today", return_value=datetime.date(2027, 1, 20)
            ),
            mock.patch(
                "web.views.this_week.file_url", side_effect=lambda f: cdn_url(str(f))
            ),
        ):
            response = self.client.get("/this-week/")
        self.assertContains(response, "Beshalah")
        self.assertContains(response, "Shoftim 4:4-5:31")
        self.assertContains(
            response, 'src="https://cdn.tanachstudy.com/archives/x.mp3"'
        )
