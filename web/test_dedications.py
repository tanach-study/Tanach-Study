"""Spec 59 (Track E 01): dedications, sponsor a day, a perek or a sefer, and the
family split of a sefer לעילוי נשמת. Off until D-28."""

import datetime
import uuid
from unittest import mock

from django.contrib.admin.sites import site
from django.test import RequestFactory, TestCase, override_settings

from tssite.content.api import HONORIFICS, Dedication, LearningShare
from tssite.progress.api import mark_learned
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
ON = {**GOOGLE_ON, **CDN_STORAGE, "DEDICATIONS_ENABLED": True}


def clock(
    year: int, month: int, day: int, hour: int = 16
) -> "mock._patch[mock.MagicMock]":
    moment = datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)
    return mock.patch("web.views.dedications._now", return_value=moment)


def today_clock(
    year: int, month: int, day: int, hour: int = 16
) -> "mock._patch[mock.MagicMock]":
    moment = datetime.datetime(year, month, day, hour, tzinfo=datetime.UTC)
    return mock.patch("web.views.today._now", return_value=moment)


class Fixture(TestCase):
    def setUp(self) -> None:
        self.recordings = [
            make_recording(
                division="ketuvim",
                section="ruth",
                section_title="Ruth",
                unit=str(n),
                audio=f"archives/ruth-{n}.mp3",
            )
            for n in range(1, 5)
        ]
        self.book = self.recordings[0].part.unit.book
        self.units = [r.part.unit for r in self.recordings]

    def approved(self, **fields: object) -> Dedication:
        values: dict[str, object] = {
            "kind": Dedication.Kind.LEILUI_NISHMAT,
            "honoree_hebrew_name": "שמואל בן רחל",
            "honorific": "ע״ה",
            "status": Dedication.Approval.APPROVED,
        }
        values.update(fields)
        return Dedication.objects.create(**values)


@override_settings(**ON)
class LinesTests(Fixture):
    def test_off_shows_nothing_and_hides_the_pages(self) -> None:
        self.approved(scope=Dedication.Scope.SEFER, book=self.book)
        with override_settings(DEDICATIONS_ENABLED=False):
            response = self.client.get("/tanach-study/perakim/ruth/1/")
            self.assertNotContains(response, "שמואל בן רחל")
            self.assertEqual(self.client.get(f"/d/{uuid.uuid4()}/").status_code, 404)
            learner = make_learner()
            self.client.force_login(learner)
            self.assertEqual(
                self.client.get("/accounts/dedications/new/").status_code, 404
            )
            self.assertEqual(
                self.client.get("/accounts/dedications/sponsor/").status_code, 404
            )

    def test_perek_and_sefer_lines_show_and_pending_never_does(self) -> None:
        self.approved(scope=Dedication.Scope.SEFER, book=self.book)
        self.approved(
            scope=Dedication.Scope.PEREK,
            unit=self.units[1],
            honoree_hebrew_name="מרים בת שרה",
        )
        self.approved(
            scope=Dedication.Scope.SEFER,
            book=self.book,
            honoree_hebrew_name="פלוני בן פלונית",
            status=Dedication.Approval.PENDING,
        )
        with clock(2026, 12, 8):
            first = self.client.get("/tanach-study/perakim/ruth/1/")
            second = self.client.get("/tanach-study/perakim/ruth/2/")
        self.assertContains(first, "The learning of this sefer is dedicated")
        self.assertContains(first, '<bdi lang="he" dir="rtl">שמואל בן רחל ע״ה</bdi>')
        self.assertNotContains(first, "מרים בת שרה")
        self.assertContains(second, "מרים בת שרה")
        for response in (first, second):
            self.assertNotContains(response, "פלוני בן פלונית")
            self.assertIn("public", response["Cache-Control"])

    def test_a_day_dedication_shows_on_its_day_only(self) -> None:
        self.approved(scope=Dedication.Scope.DAY, day=D(2026, 12, 8))
        with clock(2026, 12, 8):
            self.assertContains(
                self.client.get("/tanach-study/perakim/ruth/3/"),
                "Today's learning is dedicated",
            )
        with clock(2026, 12, 9):
            self.assertNotContains(
                self.client.get("/tanach-study/perakim/ruth/3/"), "שמואל בן רחל"
            )

    def test_a_shabbat_dedication_shows_on_friday(self) -> None:
        self.approved(scope=Dedication.Scope.DAY, day=D(2026, 12, 12))  # Shabbat
        with clock(2026, 12, 11):  # Friday
            response = self.client.get("/tanach-study/perakim/ruth/1/")
        self.assertContains(response, "שמואל בן רחל")
        self.assertContains(response, "shown on the learning day before")
        with clock(2026, 12, 12):
            self.assertNotContains(
                self.client.get("/tanach-study/perakim/ruth/1/"), "שמואל בן רחל"
            )

    def test_a_schedule_day_shows_on_that_days_perek_and_on_today(self) -> None:
        learner = make_learner()
        schedule = Schedule.objects.create(
            owner=learner,
            name="Ruth",
            track="sefer:ruth",
            start_date=D(2026, 12, 6),  # Sunday: perek 1; Tuesday: perek 3
            timezone="America/New_York",
        )
        self.approved(
            scope=Dedication.Scope.SCHEDULE_DAY, schedule=schedule, day=D(2026, 12, 8)
        )
        with clock(2026, 12, 8):
            self.assertContains(
                self.client.get("/tanach-study/perakim/ruth/3/"), "שמואל בן רחל"
            )
            self.assertNotContains(
                self.client.get("/tanach-study/perakim/ruth/2/"), "שמואל בן רחל"
            )
        self.client.force_login(learner)
        with today_clock(2026, 12, 8):
            self.assertContains(self.client.get("/accounts/today/"), "שמואל בן רחל")
        with today_clock(2026, 12, 9):
            self.assertNotContains(self.client.get("/accounts/today/"), "שמואל בן רחל")

    def test_sephardic_honorifics_come_first(self) -> None:
        values = [value for value, _label in HONORIFICS]
        self.assertLess(values.index("נ״ע"), values.index("ז״ל"))
        self.assertLess(values.index("ע״ה"), values.index("ז״ל"))


@override_settings(**ON)
class SplitTests(Fixture):
    def test_a_family_split_of_ruth(self) -> None:
        son = make_learner("avi")
        self.client.force_login(son)
        form = {
            "kind": "leilui_nishmat",
            "book": str(self.book.id),
            "honoree_hebrew_name": "יעקב בן לאה",
            "honorific": "נ״ע",
            "honoree_name": "Jack Cohen",
            "dedicated_by": "his children",
        }
        preview = self.client.post("/accounts/dedications/new/", form)
        self.assertContains(preview, "Preview")
        self.assertFalse(Dedication.objects.exists())
        saved = self.client.post(
            "/accounts/dedications/new/", {**form, "action": "save"}
        )
        dedication = Dedication.objects.get()
        self.assertRedirects(
            saved,
            f"/accounts/dedications/{dedication.public_id}/?new=1",
            fetch_redirect_response=False,
        )
        self.assertTrue(dedication.personal)
        self.assertEqual(LearningShare.objects.filter(dedication=dedication).count(), 4)

        # Each sibling takes a perek; one learns it
        take = f"/accounts/dedications/{dedication.public_id}/take/"
        self.client.post(take, {"unit": self.units[0].id, "name": "Avi"})
        sister = make_learner("dina")
        self.client.force_login(sister)
        self.client.post(take, {"unit": self.units[1].id, "name": "Dina"})
        gone = self.client.post(take, {"unit": self.units[0].id, "name": "Dina"})
        self.assertIn("note=gone", gone["Location"])
        mark_learned(
            sister,
            self.recordings[1].id,
            D(2026, 12, 8),
            datetime.datetime.now(datetime.UTC),
        )

        self.client.logout()
        page = self.client.get(f"/d/{dedication.public_id}/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["X-Robots-Tag"], "noindex")
        self.assertIn("public", page["Cache-Control"])
        self.assertContains(page, "יעקב בן לאה נ״ע")
        self.assertContains(page, "1 of 4 perakim learned · 2 taken")
        self.assertContains(page, "Avi")
        self.assertContains(page, "Dina ✓")
        self.assertNotContains(page, "@example.com")
        # Personal dedications never show on the perek pages
        self.assertNotContains(
            self.client.get("/tanach-study/perakim/ruth/1/"), "יעקב בן לאה"
        )

    def test_learning_before_taking_does_not_count(self) -> None:
        learner = make_learner()
        mark_learned(
            learner,
            self.recordings[0].id,
            D(2026, 12, 1),
            datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC),
        )
        self.client.force_login(learner)
        self.client.post(
            "/accounts/dedications/new/",
            {
                "kind": "leilui_nishmat",
                "book": str(self.book.id),
                "honoree_hebrew_name": "יעקב בן לאה",
                "action": "save",
            },
        )
        dedication = Dedication.objects.get()
        self.client.post(
            f"/accounts/dedications/{dedication.public_id}/take/",
            {"unit": self.units[0].id, "name": "Dina"},
        )
        page = self.client.get(f"/d/{dedication.public_id}/")
        self.assertContains(page, "0 of 4 perakim learned · 1 taken")

    def test_the_create_page_is_private(self) -> None:
        response = self.client.get("/accounts/dedications/new/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])


@override_settings(**ON)
class SponsorTests(Fixture):
    form = {
        "kind": "leilui_nishmat",
        "scope": "day",
        "day": "2026-12-08",
        "honoree_hebrew_name": "רבקה בת שרה",
        "honorific": "ע״ה",
        "action": "save",
    }

    def test_the_fake_provider_records_a_pending_request_and_takes_nothing(
        self,
    ) -> None:
        self.client.force_login(make_learner())
        response = self.client.post("/accounts/dedications/sponsor/", self.form)
        dedication = Dedication.objects.get()
        self.assertEqual(dedication.status, Dedication.Approval.PENDING)
        self.assertEqual(dedication.payment, Dedication.Payment.NONE)
        self.assertTrue(dedication.payment_ref.startswith("TS-DED-"))
        self.assertIn(f"sent={dedication.payment_ref}", response["Location"])
        with clock(2026, 12, 8):
            self.assertNotContains(
                self.client.get("/tanach-study/perakim/ruth/1/"), "רבקה בת שרה"
            )
        # Staff approve it in the admin, and it shows
        admin = site.get_model_admin(Dedication)
        request = RequestFactory().post("/admin/")
        with mock.patch.object(admin, "message_user"):
            admin.approve(request, Dedication.objects.all())  # type: ignore[attr-defined]  # the admin action
        with clock(2026, 12, 8):
            self.assertContains(
                self.client.get("/tanach-study/perakim/ruth/1/"), "רבקה בת שרה"
            )

    @override_settings(
        DEDICATION_PAYMENT_PROVIDER="donorbox",
        DONORBOX_DEDICATION_URL="https://donorbox.org/tanach-study",
        DEDICATION_PRICES={"day": 180},
    )
    def test_donorbox_gets_the_reference_and_the_price(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.post("/accounts/dedications/sponsor/", self.form)
        dedication = Dedication.objects.get()
        self.assertEqual(dedication.payment, Dedication.Payment.STARTED)
        self.assertEqual(dedication.amount_dollars, 180)
        self.assertEqual(
            response["Location"],
            f"https://donorbox.org/tanach-study?comment={dedication.payment_ref}&amount=180",
        )
        self.assertEqual(dedication.status, Dedication.Approval.PENDING)

    def test_a_shabbat_day_preview_explains_the_friday_rule(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.post(
            "/accounts/dedications/sponsor/",
            {**self.form, "day": "2026-12-12", "action": "preview"},
        )
        self.assertContains(response, "shows on the learning day before it")
        self.assertFalse(Dedication.objects.exists())

    def test_a_perek_needs_a_real_perek(self) -> None:
        self.client.force_login(make_learner())
        response = self.client.post(
            "/accounts/dedications/sponsor/",
            {**self.form, "scope": "perek", "book": str(self.book.id), "perek": "9"},
        )
        self.assertContains(response, "That perek isn&#x27;t in this sefer.")
        self.assertFalse(Dedication.objects.exists())
