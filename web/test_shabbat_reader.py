"""Spec 68 (Track E 06): the weekly Shabbat reader by email. Off until D-38
(SHABBAT_READER_ENABLED)."""

import datetime
import io

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.content.api import (
    FakeFetcher,
    ReaderItem,
    ReaderSource,
    ReaderWeek,
    Status,
    collect_week,
    parse_feed,
    week_ready,
)
from tssite.progress.api import LearnerSettings
from tssite.reminders.api import ReaderSubscription, reader_send_day, send_due_reader
from tssite.testing import GOOGLE_ON, make_learner

SITE = "https://www.example.com"
SHABBAT = datetime.date(2026, 12, 12)
# Thursday December 10, 2026, 6:05 PM in New York
THURSDAY_6PM_NY = datetime.datetime(2026, 12, 10, 23, 5, tzinfo=datetime.UTC)
LONG = (
    "Yosef dreams of sheaves. His brothers hear it. "
    "Then a third sentence nobody may copy. And a fourth one."
)

FEED = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Writer</title>
<item><title>Dreams and their keepers</title><link>https://writer.example/dreams</link>
<guid>w-1</guid><pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate>
<description>&lt;p&gt;One. Two. Three.&lt;/p&gt;</description></item>
<item><title>Last week</title><link>https://writer.example/old</link>
<pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate><description>Old.</description></item>
</channel></rss>"""


@override_settings(
    SHABBAT_READER_ENABLED=True,
    REMINDER_SITE_URL=SITE,
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    REMINDER_SENDER="django",
    **GOOGLE_ON,
)
class ShabbatReaderTests(TestCase):
    def setUp(self) -> None:
        self.sabato = self.source(
            "sabato",
            "Rav Shabtai Sabato",
            tradition=ReaderSource.Tradition.SEPHARDIC,
            sort=50,
            hebrew_name="הרב שבתי סבתו",
        )
        self.israel = self.source("alex-israel", "Rabbi Alex Israel", sort=1)
        self.sacks = self.source("sacks", "Rabbi Sacks", sort=2)
        self.week = ReaderWeek.objects.create(shabbat=SHABBAT)
        self.item(self.israel, "The Parsha Discussion", excerpt=LONG)
        self.item(self.sabato, "חלומות", language="he", excerpt="אחת. שתיים.")
        self.item(self.sacks, "Covenant and Conversation")
        self.user = make_learner("noa")
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        self.subscription = ReaderSubscription.objects.create(
            user=self.user, enabled=True
        )
        self.subscription.sources.set([self.sabato, self.israel])

    def source(self, key: str, name: str, **fields: object) -> ReaderSource:
        values: dict[str, object] = {
            "key": key,
            "name": name,
            "status": Status.PUBLISHED,
            "topics": ["parasha"],
        }
        values.update(fields)
        return ReaderSource.objects.create(**values)

    def item(self, source: ReaderSource, title: str, **fields: object) -> ReaderItem:
        values: dict[str, object] = {
            "week": self.week,
            "source": source,
            "title": title,
            "url": f"https://writer.example/{source.key}/{len(title)}",
            "synopsis": f"Our synopsis of {title}.",
        }
        values.update(fields)
        return ReaderItem.objects.create(**values)

    def approve(self) -> None:
        self.week.approved_at = timezone.now()
        self.week.save()

    def sent(self) -> EmailMultiAlternatives:
        message = mail.outbox[-1]
        assert isinstance(message, EmailMultiAlternatives)
        return message

    def test_nothing_sends_until_staff_approve_the_week(self) -> None:
        report = send_due_reader(THURSDAY_6PM_NY)
        self.assertEqual(report.sent, [])
        self.assertEqual(mail.outbox, [])
        self.approve()
        self.assertEqual(send_due_reader(THURSDAY_6PM_NY).sent, ["noa@example.com"])

    def test_one_email_a_week_with_only_chosen_writers(self) -> None:
        self.approve()
        send_due_reader(THURSDAY_6PM_NY)
        send_due_reader(THURSDAY_6PM_NY + datetime.timedelta(minutes=15))
        self.assertEqual(len(mail.outbox), 1)
        message = self.sent()
        self.assertEqual(message.to, ["noa@example.com"])
        self.assertIn("The Parsha Discussion", message.body)
        self.assertIn("חלומות", message.body)
        self.assertNotIn("Covenant and Conversation", message.body)
        self.assertIn(
            "/accounts/reader/unsubscribe/", message.extra_headers["List-Unsubscribe"]
        )
        # English first, then the Hebrew pieces in their own RTL section
        html = str(message.alternatives[0][0])
        self.assertIn('lang="he" dir="rtl"', html)
        self.assertLess(html.index("The Parsha Discussion"), html.index("חלומות"))

    def test_link_permission_never_shows_beyond_the_excerpt(self) -> None:
        self.approve()
        send_due_reader(THURSDAY_6PM_NY)
        body = self.sent().body
        self.assertIn("Yosef dreams of sheaves. His brothers hear it.", body)
        self.assertNotIn("third sentence", body)
        self.assertNotIn("fourth", body)

    def test_full_permission_may_show_the_piece_and_pdf(self) -> None:
        self.israel.permission = ReaderSource.Permission.FULL
        self.israel.save()
        ReaderItem.objects.filter(source=self.israel).update(
            pdf_url="https://writer.example/a.pdf"
        )
        self.approve()
        send_due_reader(THURSDAY_6PM_NY)
        body = self.sent().body
        self.assertIn("third sentence", body)
        self.assertIn("https://writer.example/a.pdf", body)

    def test_pieces_added_after_approval_wait(self) -> None:
        self.approve()
        later = self.item(self.israel, "Added after approval")
        ReaderItem.objects.filter(pk=later.pk).update(
            created_at=timezone.now() + datetime.timedelta(minutes=5)
        )
        send_due_reader(THURSDAY_6PM_NY)
        self.assertNotIn("Added after approval", self.sent().body)

    def test_sephardic_writers_come_first(self) -> None:
        self.item(self.sabato, "A Sephardic piece in English")
        self.approve()
        send_due_reader(THURSDAY_6PM_NY)
        body = self.sent().body
        self.assertLess(
            body.index("A Sephardic piece in English"),
            body.index("The Parsha Discussion"),
        )

    def test_language_and_topics_filter(self) -> None:
        self.subscription.language = ReaderSubscription.Language.ENGLISH
        self.subscription.topics = ["halacha"]
        self.subscription.save()
        self.item(self.israel, "A halacha piece", topics=["halacha"])
        self.approve()
        send_due_reader(THURSDAY_6PM_NY)
        body = self.sent().body
        self.assertIn("A halacha piece", body)
        self.assertNotIn("The Parsha Discussion", body)
        self.assertNotIn("חלומות", body)

    def test_send_day_moves_off_a_chag_and_never_sends_on_one(self) -> None:
        self.assertEqual(reader_send_day(SHABBAT), datetime.date(2026, 12, 10))
        # Thursday April 22, 2027 is the first day of Pesach: Wednesday instead
        self.assertEqual(
            reader_send_day(datetime.date(2027, 4, 24)), datetime.date(2027, 4, 21)
        )
        self.approve()
        # Wednesday at 6 PM is not the day; Friday and Shabbat never are
        for hours in (-24, 24, 48):
            report = send_due_reader(THURSDAY_6PM_NY + datetime.timedelta(hours=hours))
            self.assertEqual(report.sent, [])
        # Before 6 PM local
        self.assertEqual(
            send_due_reader(THURSDAY_6PM_NY - datetime.timedelta(hours=2)).sent, []
        )

    def test_off_sends_nothing_and_hides_pages(self) -> None:
        self.approve()
        with override_settings(SHABBAT_READER_ENABLED=False):
            self.assertEqual(send_due_reader(THURSDAY_6PM_NY).sent, [])
            self.client.force_login(self.user)
            self.assertEqual(self.client.get("/accounts/reader/").status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_settings_page_saves_choices(self) -> None:
        self.client.force_login(self.user)
        response = self.client.get("/accounts/reader/")
        self.assertContains(response, "One Thursday email")
        html = response.content.decode()
        self.assertLess(
            html.index("Rav Shabtai Sabato"), html.index("Rabbi Alex Israel")
        )
        response = self.client.post(
            "/accounts/reader/",
            {
                "sources": [str(self.sacks.pk), "999"],
                "topics": ["family", "bogus"],
                "language": "he",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.subscription.refresh_from_db()
        self.assertFalse(self.subscription.enabled)
        self.assertEqual(self.subscription.topics, ["family"])
        self.assertEqual(self.subscription.language, "he")
        self.assertEqual(list(self.subscription.sources.all()), [self.sacks])
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))

    def test_unsubscribe_link(self) -> None:
        url = f"/accounts/reader/unsubscribe/{self.subscription.unsubscribe_token}/"
        self.assertContains(self.client.get(url), "Stop the Shabbat reader?")
        self.subscription.refresh_from_db()
        self.assertTrue(self.subscription.enabled)
        self.assertContains(self.client.post(url), "You're unsubscribed")
        self.subscription.refresh_from_db()
        self.assertFalse(self.subscription.enabled)

    def test_week_needs_every_synopsis(self) -> None:
        self.item(self.israel, "No synopsis yet", synopsis="")
        self.assertEqual(len(week_ready(self.week)), 1)

    def test_admin_approve_refuses_missing_synopsis(self) -> None:
        self.item(self.israel, "No synopsis yet", synopsis="")
        User.objects.create_superuser("staff", "s@example.invalid", "pw")
        self.client.login(username="staff", password="pw")
        self.client.post(
            "/admin/tssite/readerweek/",
            {"action": "approve", "_selected_action": [self.week.pk]},
        )
        self.week.refresh_from_db()
        self.assertIsNone(self.week.approved_at)
        ReaderItem.objects.filter(synopsis="").update(synopsis="Checked.")
        self.client.post(
            "/admin/tssite/readerweek/",
            {"action": "approve", "_selected_action": [self.week.pk]},
        )
        self.week.refresh_from_db()
        self.assertIsNotNone(self.week.approved_at)


class FeedTests(TestCase):
    def test_collects_this_weeks_pieces_with_a_short_excerpt(self) -> None:
        source = ReaderSource.objects.create(
            key="w",
            name="Writer",
            feed_url="https://writer.example/feed",
            topics=["parasha"],
        )
        fetcher = FakeFetcher({"https://writer.example/feed": FEED})
        self.assertEqual(collect_week(SHABBAT, fetcher, [source]), {"w": 1})
        self.assertEqual(collect_week(SHABBAT, fetcher, [source]), {"w": 0})
        item = ReaderItem.objects.get()
        self.assertEqual(item.title, "Dreams and their keepers")
        self.assertEqual(item.excerpt, "One. Two.")
        self.assertEqual(item.synopsis, "")
        self.assertEqual(item.topics, ["parasha"])

    def test_refuses_a_feed_with_entities(self) -> None:
        bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss>&a;</rss>'
        with self.assertRaises(ValueError):
            parse_feed(bomb)

    def test_seed_loads_ten_unpublished_sephardic_first(self) -> None:
        call_command("seed_reader_sources", stdout=io.StringIO())
        rows = list(ReaderSource.objects.order_by("sort"))
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(r.status == Status.DRAFT for r in rows))
        self.assertEqual(rows[0].hebrew_name, "הרב שבתי סבתו")
        self.assertEqual(
            [r.tradition for r in rows[:3]], [ReaderSource.Tradition.SEPHARDIC] * 3
        )

    def test_collect_command_without_fetching_says_so(self) -> None:
        out = io.StringIO()
        call_command("collect_reader_items", "--shabbat", "2026-12-12", stdout=out)
        self.assertIn("READER_FETCH_ENABLED is off", out.getvalue())
