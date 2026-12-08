"""N2: QR codes on the sefer packet, and the optional Friday-morning email of the
week's printable packet. Both are off with the print center (D-17)."""

import datetime
import io
import re
import uuid

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.content.api import Language, PerekSummary, Status
from tssite.library.api import Unit
from tssite.progress.api import LearnerSettings, is_rest_day
from tssite.reminders.api import (
    OutboundMessage,
    friday_send_day,
    send_due_friday_packets,
)
from tssite.schedules.api import Schedule
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

D = datetime.date
SITE = "https://www.example.com"


def utc(year: int, month: int, day: int, hour: int, minute: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC)


# Friday December 11, 2026, 8:05 AM in New York
FRIDAY_8AM_NY = utc(2026, 12, 11, 13, 5)

ON = override_settings(PRINT_CENTER_ENABLED=True, **CDN_STORAGE)


@ON
class SeferQrTests(TestCase):
    def setUp(self) -> None:
        for n in (1, 2, 3):
            make_recording(
                division="ketuvim", section="ruth", section_title="Ruth", unit=str(n)
            )

    def test_each_perek_page_has_a_qr_code_of_its_address(self) -> None:
        page = self.client.get("/print/sefer/ruth/").content.decode()
        codes = re.findall(r'<span class="perek-qr">(<svg.*?</svg>)</span>', page, re.S)
        self.assertEqual(len(codes), 4)
        for n, code in enumerate(codes, start=1):
            self.assertIn(f"<title>QR code: Ruth {n}</title>", code)
            self.assertIn('role="img"', code)
        self.assertEqual(len(set(codes)), 4, "every perek has its own code")
        # the address is printed beside it, for a reader without a camera
        for n in (1, 2, 3, 4):
            self.assertIn(f"http://testserver/tanach-study/perakim/ruth/{n}/", page)

    def test_the_same_address_gives_the_same_code_and_a_new_one_a_new_code(
        self,
    ) -> None:
        from web.qr import qr_svg

        one = "https://www.tanachstudy.com/tanach-study/perakim/ruth/1/"
        two = "https://www.tanachstudy.com/tanach-study/perakim/ruth/2/"
        self.assertEqual(qr_svg(one, "a"), qr_svg(one, "a"))
        self.assertNotEqual(qr_svg(one, "a"), qr_svg(two, "a"))

    def test_an_address_stays_small_enough_to_scan_from_paper(self) -> None:
        import segno

        address = (
            "https://www.tanachstudy.com/tanach-study/perakim/divrei-hayamim-1/29/"
        )
        self.assertLessEqual(int(segno.make(address, error="m").version or 0), 6)

    def test_the_code_is_black_on_white_with_a_quiet_zone(self) -> None:
        from web.qr import qr_svg

        svg = str(qr_svg("https://example.org/a", "label"))
        self.assertIn("#000", svg)
        self.assertIn("#fff", svg)
        self.assertNotIn("<script", svg)

    @override_settings(PRINT_CENTER_ENABLED=False)
    def test_nothing_while_the_print_center_is_off(self) -> None:
        self.assertEqual(self.client.get("/print/sefer/ruth/").status_code, 404)


class FailingSender:
    def send(self, message: EmailMultiAlternatives) -> None:
        raise RuntimeError("SES is down")


def sent_message() -> EmailMultiAlternatives:
    message = mail.outbox[-1]
    assert isinstance(message, EmailMultiAlternatives)
    return message


PACKET_ON = {"FRIDAY_PACKET_ENABLED": True, "PRINT_CENTER_ENABLED": True}


@override_settings(
    REMINDER_SITE_URL=SITE,
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    REMINDERS_ENABLED=True,
    **PACKET_ON,
    **GOOGLE_ON,
    **CDN_STORAGE,
)
class FridayPacketTests(TestCase):
    def setUp(self) -> None:
        self.recordings = [make_recording(unit=str(n)) for n in range(1, 21)]
        self.user = self.learner("dina")

    def learner(
        self, username: str, zone: str = "America/New_York", verified: bool = True
    ) -> User:
        user = make_learner(username)
        EmailAddress.objects.create(
            user=user, email=user.email, verified=verified, primary=True
        )
        LearnerSettings.objects.create(
            user=user, timezone=zone, friday_packet_enabled=True
        )
        Schedule.objects.create(
            owner=user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone=zone,
        )
        return user

    def summary(self, n: int, body: str, language: str = Language.ENGLISH) -> None:
        PerekSummary.objects.create(
            unit=Unit.objects.get(book__slug="yehoshua", slug=str(n)),
            language=language,
            body=body,
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )

    def test_the_email_lists_the_week_and_its_summaries_with_the_names_changed(
        self,
    ) -> None:
        self.summary(1, "The LORD tells Yehoshua to be strong.")
        self.summary(1, "ויאמר יהוה אל יהושע חזק", Language.HEBREW)
        self.summary(2, "Two spies enter Yericho.")
        report = send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertEqual(report.sent, ["dina@example.com"])
        message = sent_message()
        self.assertEqual(message.subject, "Your Shabbat packet: 6 perakim to print")
        self.assertEqual(message.to, ["dina@example.com"])
        self.assertEqual(message.from_email, "Tanach Study <reminders@example.com>")
        body = message.body
        # Sunday to Friday, one perek a learning day
        self.assertIn("Sunday (", body)
        self.assertIn("Friday (", body)
        self.assertIn("Yehoshua 1 (יהושע א׳)", body)
        self.assertIn("Yehoshua 6", body)
        self.assertNotIn("Saturday", body)
        # the Name is changed, in both languages, in the text and the HTML
        self.assertIn("The L-RD tells Yehoshua to be strong.", body)
        self.assertIn("ויאמר ה׳ אל יהושע חזק", body)
        html = str(message.alternatives[0][0])
        self.assertIn("The L-RD tells Yehoshua to be strong.", html)
        self.assertIn("ויאמר ה׳ אל יהושע חזק", html)
        for text in (body, html):
            self.assertNotIn("LORD", text)
            self.assertNotIn("יהוה", text)
        self.assertIn("Two spies enter Yericho.", body)
        self.assertIn("treat with respect", body)
        # the button opens the printable packet for this week
        self.assertIn(f"{SITE}/accounts/print/week/?week=2026-12-06", body)
        self.assertEqual(message.alternatives[0][1], "text/html")

    def test_a_perek_without_a_summary_is_listed_but_has_no_section(self) -> None:
        self.summary(1, "Only the first.")
        send_due_friday_packets(FRIDAY_8AM_NY)
        body = sent_message().body
        self.assertIn("== Yehoshua 1", body)
        self.assertNotIn("== Yehoshua 2", body)
        self.assertIn("Yehoshua 2", body)  # still in the day list

    def test_a_draft_summary_is_never_sent(self) -> None:
        PerekSummary.objects.create(
            unit=Unit.objects.get(book__slug="yehoshua", slug="1"),
            body="Not approved yet.",
            status=Status.DRAFT,
        )
        send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertNotIn("Not approved yet.", sent_message().body)

    def test_one_a_week_and_reruns_do_nothing(self) -> None:
        send_due_friday_packets(FRIDAY_8AM_NY)
        for minutes in (15, 30):
            again = send_due_friday_packets(
                FRIDAY_8AM_NY + datetime.timedelta(minutes=minutes)
            )
            self.assertEqual(again.sent, [])
            self.assertEqual(again.skipped, {"already sent this week": 1})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            LearnerSettings.objects.get().last_friday_packet_on, D(2026, 12, 11)
        )
        row = OutboundMessage.objects.get()
        self.assertEqual((row.kind, row.provider_id), ("weekly", "friday-packet"))
        # the next Friday there is another one
        send_due_friday_packets(FRIDAY_8AM_NY + datetime.timedelta(days=7))
        self.assertEqual(len(mail.outbox), 2)

    def test_the_window_is_friday_morning(self) -> None:
        self.assertEqual(send_due_friday_packets(utc(2026, 12, 11, 12, 55)).sent, [])
        self.assertEqual(len(send_due_friday_packets(utc(2026, 12, 11, 13, 0)).sent), 1)
        self.user2 = self.learner("eli")
        late = send_due_friday_packets(utc(2026, 12, 11, 16, 30))  # 11:30 AM
        self.assertEqual(late.sent, [])

    def test_no_other_day_gets_one(self) -> None:
        for day in (6, 7, 8, 9, 10, 12):  # Sunday to Thursday, and Shabbat
            self.assertEqual(
                send_due_friday_packets(utc(2026, 12, day, 13, 5)).sent, [], day
            )
        self.assertEqual(mail.outbox, [])

    def test_never_on_a_rest_day_in_any_year(self) -> None:
        day = D(2026, 1, 1)
        while day < D(2028, 1, 1):
            chosen = friday_send_day(day)
            self.assertFalse(is_rest_day(chosen), f"{chosen} is a rest day")
            sunday = day - datetime.timedelta(days=(day.weekday() + 1) % 7)
            self.assertGreaterEqual(chosen, sunday)
            self.assertLessEqual(chosen, sunday + datetime.timedelta(days=5))
            day += datetime.timedelta(days=1)

    def test_a_friday_yom_tov_moves_it_to_the_day_before(self) -> None:
        # Shavuot 5787 starts on Friday June 11, 2027
        self.assertTrue(is_rest_day(D(2027, 6, 11)))
        self.assertEqual(friday_send_day(D(2027, 6, 9)), D(2027, 6, 10))
        Schedule.objects.update(start_date=D(2027, 6, 6))
        friday = send_due_friday_packets(utc(2027, 6, 11, 12, 5))  # 8:05 on yom tov
        self.assertEqual(friday.sent, [])
        thursday = send_due_friday_packets(utc(2027, 6, 10, 12, 5))
        self.assertEqual(len(thursday.sent), 1)
        self.assertEqual(
            LearnerSettings.objects.get().last_friday_packet_on, D(2027, 6, 10)
        )

    def test_it_is_for_those_who_asked(self) -> None:
        LearnerSettings.objects.update(friday_packet_enabled=False)
        report = send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertEqual((report.sent, report.skipped), ([], {}))

    def test_an_unverified_address_gets_nothing(self) -> None:
        EmailAddress.objects.update(verified=False)
        report = send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertEqual(report.skipped, {"no verified email": 1})

    def test_a_week_with_nothing_in_it_sends_nothing(self) -> None:
        Schedule.objects.update(start_date=D(2027, 3, 1))  # not started
        report = send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertEqual(report.skipped, {"nothing this week": 1})
        Schedule.objects.all().delete()
        self.assertEqual(
            send_due_friday_packets(FRIDAY_8AM_NY + datetime.timedelta(minutes=5)).sent,
            [],
        )

    def test_a_failed_send_is_tried_again(self) -> None:
        report = send_due_friday_packets(FRIDAY_8AM_NY, sender=FailingSender())
        self.assertEqual(report.failed, ["dina@example.com"])
        self.assertIsNone(LearnerSettings.objects.get().last_friday_packet_on)
        self.assertFalse(OutboundMessage.objects.exists())
        again = send_due_friday_packets(FRIDAY_8AM_NY + datetime.timedelta(minutes=15))
        self.assertEqual(len(again.sent), 1)

    def test_a_dry_run_sends_and_records_nothing(self) -> None:
        report = send_due_friday_packets(FRIDAY_8AM_NY, dry_run=True)
        self.assertEqual(report.sent, ["dina@example.com"])
        self.assertEqual(mail.outbox, [])
        self.assertIsNone(LearnerSettings.objects.get().last_friday_packet_on)

    def test_the_learners_own_time_zone_decides_the_day(self) -> None:
        LearnerSettings.objects.update(timezone="Asia/Jerusalem")
        Schedule.objects.update(timezone="Asia/Jerusalem")
        # 8:05 on Friday in Jerusalem is 06:05 UTC: not yet Friday morning in New York
        report = send_due_friday_packets(utc(2026, 12, 11, 6, 5))
        self.assertEqual(len(report.sent), 1)

    def test_the_unsubscribe_link_stops_only_the_friday_packet(self) -> None:
        LearnerSettings.objects.update(reminder_enabled=True, weekly_email_enabled=True)
        send_due_friday_packets(FRIDAY_8AM_NY)
        message = sent_message()
        token = LearnerSettings.objects.get().unsubscribe_token
        link = f"{SITE}/accounts/reminders/unsubscribe/{token}/?list=friday"
        self.assertEqual(message.extra_headers["List-Unsubscribe"], f"<{link}>")
        self.assertIn(link, message.body)
        path = f"/accounts/reminders/unsubscribe/{token}/?list=friday"
        self.assertContains(self.client.get(path), "Stop the Friday packet email?")
        self.assertTrue(LearnerSettings.objects.get().friday_packet_enabled)
        self.assertContains(self.client.post(path), "No more Friday packet emails")
        row = LearnerSettings.objects.get()
        self.assertFalse(row.friday_packet_enabled)
        self.assertTrue(row.reminder_enabled)
        self.assertTrue(row.weekly_email_enabled)
        unknown = self.client.get(
            f"/accounts/reminders/unsubscribe/{uuid.uuid4()}/?list=friday"
        )
        self.assertEqual(unknown.status_code, 404)


@override_settings(**GOOGLE_ON, **CDN_STORAGE)
class FridayPacketOffTests(TestCase):
    def setUp(self) -> None:
        self.user = make_learner("dina")
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        LearnerSettings.objects.create(
            user=self.user, timezone="America/New_York", friday_packet_enabled=True
        )
        make_recording(unit="1")
        Schedule.objects.create(
            owner=self.user,
            name="All of Nach",
            track="nach",
            start_date=D(2026, 12, 6),
            timezone="America/New_York",
        )

    def test_off_by_default_even_for_someone_who_opted_in(self) -> None:
        report = send_due_friday_packets(FRIDAY_8AM_NY)
        self.assertEqual(report.sent, [])
        self.assertEqual(report.skipped, {"the Friday packet is off": 1})
        self.assertEqual(mail.outbox, [])

    @override_settings(FRIDAY_PACKET_ENABLED=True, PRINT_CENTER_ENABLED=False)
    def test_it_needs_the_print_center_too(self) -> None:
        self.assertEqual(send_due_friday_packets(FRIDAY_8AM_NY).sent, [])

    @override_settings(PRINT_CENTER_ENABLED=True, FRIDAY_PACKET_ENABLED=False)
    def test_and_its_own_switch(self) -> None:
        self.assertEqual(send_due_friday_packets(FRIDAY_8AM_NY).sent, [])

    def test_the_command_refuses_while_it_is_off(self) -> None:
        with self.assertRaises(CommandError):
            call_command("send_friday_packet", "--dry-run", stdout=io.StringIO())

    @override_settings(**PACKET_ON, REMINDERS_ENABLED=False)
    def test_the_command_needs_reminders_on_to_send_but_not_to_list(self) -> None:
        with self.assertRaises(CommandError):
            call_command("send_friday_packet", stdout=io.StringIO())
        out = io.StringIO()
        call_command(
            "send_friday_packet", "--dry-run", "--now=2026-12-11T13:05Z", stdout=out
        )
        self.assertIn("would send 1, failed 0", out.getvalue())
        self.assertEqual(mail.outbox, [])

    @override_settings(**PACKET_ON, REMINDERS_ENABLED=True, REMINDER_SENDER="django")
    def test_the_command_sends(self) -> None:
        out = io.StringIO()
        call_command("send_friday_packet", "--now=2026-12-11T13:05Z", stdout=out)
        self.assertIn("sent 1, failed 0", out.getvalue())
        self.assertEqual(len(mail.outbox), 1)

    def test_the_settings_page_does_not_mention_it_while_off(self) -> None:
        self.client.force_login(self.user)
        page = self.client.get("/accounts/reminders/")
        self.assertNotContains(page, "Shabbat packet")
        self.client.post(
            "/accounts/reminders/", {"time": "07:00", "timezone": "", "weekly": "on"}
        )
        # saving the page cannot undo a choice made while it was on
        self.assertTrue(LearnerSettings.objects.get().friday_packet_enabled)

    @override_settings(**PACKET_ON)
    def test_the_settings_page_offers_it_while_on(self) -> None:
        LearnerSettings.objects.update(friday_packet_enabled=False)
        self.client.force_login(self.user)
        page = self.client.get("/accounts/reminders/")
        self.assertContains(page, "my Shabbat packet")
        self.assertNotRegex(page.content.decode(), r'name="friday"[^>]* checked')
        response = self.client.post(
            "/accounts/reminders/", {"friday": "on", "time": "07:00", "timezone": ""}
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(LearnerSettings.objects.get().friday_packet_enabled)
        self.client.post("/accounts/reminders/", {"time": "07:00", "timezone": ""})
        self.assertFalse(LearnerSettings.objects.get().friday_packet_enabled)
