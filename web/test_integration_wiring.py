"""Integration 02: the places where one track's feature uses another's, each
still off by default. No network; fake models and stand-in Sefaria answers."""

import datetime
import io
import json
from collections.abc import Sequence
from unittest import mock

from allauth.account.models import EmailAddress
from django.core.cache import cache
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone, translation
from django.utils.translation import gettext
from oauth2_provider.models import get_access_token_model, get_application_model

from tssite.ask.api import (
    IndexReport,
    Passage,
    TranscriptChunk,
    ask,
    index_published_transcripts,
    replace_chunks,
)
from tssite.content.api import (
    DiscussionPrompt,
    OutsidePassage,
    Piece,
    ReaderItem,
    ReaderSource,
    ReaderWeek,
    Status,
)
from tssite.management.commands import generate_topics
from tssite.progress.api import LearnerSettings, add_recording, create_playlist
from tssite.reminders.api import ReaderSubscription, browse_tree, reader_email
from tssite.schedules.api import Schedule, week_for
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording
from tssite.transcripts.api import Transcript, TranscriptSegment, TranscriptStatus
from web.views.front_door import door_context

NOW = datetime.datetime(2026, 12, 8, 15, tzinfo=datetime.UTC)
ASK_ON: dict[str, object] = {"ASK_ENABLED": True, "ASK_PROVIDER": "fake"}
GIDEON = "Gideon was threshing wheat in a winepress to hide it from Midian."


def published_transcript(recording_id: int) -> Transcript:
    transcript = Transcript.objects.create(
        recording_id=recording_id, status=TranscriptStatus.PUBLISHED
    )
    for i, (start, text) in enumerate(
        [(0, "Welcome to Shoftim, perek 6."), (760_000, GIDEON)]
    ):
        TranscriptSegment.objects.create(
            transcript=transcript,
            index=i,
            start_ms=start,
            end_ms=start + 50_000,
            text=text,
        )
    return transcript


@override_settings(**ASK_ON)
class AskTranscriptTests(TestCase):
    """Ask (Track C) quotes Track B's reviewed transcripts and links to the moment."""

    def setUp(self) -> None:
        cache.clear()
        self.recording = make_recording(section="shofetim", unit="6")

    def test_index_from_published_transcripts_only(self) -> None:
        transcript = published_transcript(self.recording.pk)
        draft = make_recording(section="shofetim", unit="7")
        Transcript.objects.create(recording=draft)  # a machine draft (C-3)
        report = IndexReport()
        index_published_transcripts(report, seconds=10)
        self.assertEqual(report.files, 1)
        chunks = list(TranscriptChunk.objects.all())
        self.assertEqual({c.recording_id for c in chunks}, {self.recording.pk})
        self.assertTrue(all(c.published for c in chunks))
        self.assertEqual({c.transcript_id for c in chunks}, {transcript.pk})
        self.assertEqual(chunks[0].source, f"transcript:{transcript.pk}")

    def test_build_ask_index_command(self) -> None:
        from django.core.management import call_command

        published_transcript(self.recording.pk)
        out = io.StringIO()
        call_command("build_ask_index", "--transcripts", "--seconds", "10", stdout=out)
        self.assertIn("published transcripts", out.getvalue())
        self.assertTrue(TranscriptChunk.objects.filter(published=True).exists())
        with self.assertRaises(CommandError):
            call_command("build_ask_index", stdout=io.StringIO())

    def test_listen_links_open_the_transcript_moment(self) -> None:
        published_transcript(self.recording.pk)
        index_published_transcripts(IndexReport(), seconds=10)
        with override_settings(TRANSCRIPT_PLAYER_ENABLED=True):
            result = ask("Why was Gideon threshing wheat in a winepress?", now=NOW)
        listen = result.listen[0]
        self.assertTrue(listen.transcript)
        self.assertIn(f"#t=760&r={self.recording.pk}", listen.url)

    def test_recording_link_while_the_player_is_off(self) -> None:
        published_transcript(self.recording.pk)
        index_published_transcripts(IndexReport(), seconds=10)
        result = ask("Why was Gideon threshing wheat in a winepress?", now=NOW)
        self.assertFalse(result.listen[0].transcript)
        self.assertIn(f"?t=760&r={self.recording.pk}", result.listen[0].url)

    def test_pilot_passages_without_a_published_transcript(self) -> None:
        replace_chunks(
            self.recording.pk,
            [Passage(760_000, 800_000, GIDEON)],
            source="t",
            published=True,
        )
        with override_settings(TRANSCRIPT_PLAYER_ENABLED=True):
            result = ask("Why was Gideon threshing wheat in a winepress?", now=NOW)
        self.assertIn("?t=760", result.listen[0].url)


class FakeOutside:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def search(self, query: str, limit: int) -> Sequence[OutsidePassage]:
        self.asked.append(query)
        return [
            OutsidePassage(
                "alex-israel",
                "R. Alex Israel",
                "Gideon",
                "https://x.example/g",
                60,
                "…",
            ),
            OutsidePassage(
                "other", "Someone", "Not allowed", "https://y.example", None, ""
            ),
        ]


@override_settings(**ASK_ON)
class AskOutsideTeachersTests(TestCase):
    """J19g: Track E's outside-teacher index plugged into Ask (D-10)."""

    def setUp(self) -> None:
        cache.clear()
        recording = make_recording(section="shofetim", unit="6")
        replace_chunks(
            recording.pk,
            [Passage(760_000, 800_000, GIDEON)],
            source="t",
            published=True,
        )

    def test_none_while_no_teacher_is_permitted(self) -> None:
        index = FakeOutside()
        result = ask("Gideon threshing wheat winepress", now=NOW, outside_index=index)
        self.assertEqual(result.outside, [])
        self.assertEqual(index.asked, [])

    @override_settings(ASK_OUTSIDE_TEACHERS=["alex-israel"])
    def test_only_permitted_teachers_and_never_in_listen(self) -> None:
        result = ask(
            "Gideon threshing wheat winepress", now=NOW, outside_index=FakeOutside()
        )
        self.assertEqual([p.teacher_key for p in result.outside], ["alex-israel"])
        self.assertNotIn("x.example", " ".join(item.url for item in result.listen))
        # Also on a cached answer and when our classes have nothing
        again = ask(
            "Gideon threshing wheat winepress", now=NOW, outside_index=FakeOutside()
        )
        self.assertTrue(again.cached)
        self.assertEqual(len(again.outside), 1)
        none = ask("Nothing about this at all", now=NOW, outside_index=FakeOutside())
        self.assertEqual(none.kind, "no_match")
        self.assertEqual(len(none.outside), 1)

    @override_settings(ASK_OUTSIDE_TEACHERS=["alex-israel"])
    def test_the_page_json_carries_them(self) -> None:
        with mock.patch("tssite.ask.service.outside_passages") as found:
            found.return_value = FakeOutside().search("", 5)[:1]
            response = self.client.post(
                "/ask/query/",
                json.dumps({"q": "Gideon threshing wheat winepress"}),
                content_type="application/json",
                HTTP_ORIGIN="http://testserver",
                HTTP_SEC_FETCH_SITE="same-origin",
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["outside"][0]["teacher"], "R. Alex Israel")


@override_settings(
    CAR_ENABLED=True,
    REMINDER_SITE_URL="https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
)
class CarPlaylistTests(TestCase):
    """The car's "My playlists" (Track F) reads Track C's playlists."""

    def setUp(self) -> None:
        self.user = make_learner()
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        self.recordings = [
            make_recording(unit=str(n), audio=f"yehoshua/{n}.mp3") for n in range(1, 4)
        ]
        self.playlist = create_playlist(self.user, "On the way to work")
        for recording in reversed(self.recordings):
            add_recording(self.playlist, recording.pk)

    def test_off_until_playlists_are_on(self) -> None:
        self.assertNotIn("playlists", browse_tree(self.user, NOW.date(), NOW))

    @override_settings(PLAYLISTS_ENABLED=True)
    def test_the_playlist_in_its_order(self) -> None:
        tree = browse_tree(self.user, NOW.date(), NOW)
        lists = tree["playlists"]
        assert isinstance(lists, dict)
        self.assertEqual(lists["title"], "My playlists")
        first = lists["lists"][0]
        self.assertEqual(first["title"], "On the way to work")
        self.assertEqual(
            [i["title"] for i in first["items"]],
            ["Yehoshua 3", "Yehoshua 2", "Yehoshua 1"],
        )
        self.client.force_login(self.user)
        response = self.client.get("/accounts/car/browse/")
        self.assertEqual(
            response.json()["playlists"]["lists"][0]["id"],
            f"playlist-{self.playlist.pk}",
        )

    @override_settings(PLAYLISTS_ENABLED=True)
    def test_a_paced_playlist_shows_only_released_items(self) -> None:
        self.playlist.pace_per_day = 1
        self.playlist.start_date = datetime.date(2026, 12, 8)
        self.playlist.save()
        tree = browse_tree(self.user, NOW.date(), NOW)
        lists = tree["playlists"]
        assert isinstance(lists, dict)
        self.assertEqual(len(lists["lists"][0]["items"]), 1)


def alexa_body(token: str = "") -> bytes:
    system: dict[str, object] = {"application": {"applicationId": "amzn1.ask.skill.ts"}}
    if token:
        system["user"] = {"userId": "amzn1.ask.account.x", "accessToken": token}
    return json.dumps(
        {
            "version": "1.0",
            "context": {"System": system},
            "request": {"type": "LaunchRequest", "timestamp": "2026-12-08T15:00:00Z"},
        }
    ).encode()


LINKED: dict[str, object] = {
    "ALEXA_ENABLED": True,
    "ALEXA_SKILL_ID": "amzn1.ask.skill.ts",
    "CONNECTOR_ENABLED": True,
    "CONNECTOR_OAUTH_ENABLED": True,
    "REMINDER_SITE_URL": "https://www.example.com",
    **GOOGLE_ON,
    **CDN_STORAGE,
}


@override_settings(**LINKED)
class AlexaLinkingTests(TestCase):
    """Alexa account linking (Track F) on Track C's OAuth (spec 76)."""

    def setUp(self) -> None:
        for n in range(1, 11):
            make_recording(unit=str(n), audio=f"yehoshua/{n}.mp3")
        self.public = make_recording(
            section="shofetim", unit="6", audio="shofetim/6.mp3"
        )
        self.user = make_learner()
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        Schedule.objects.create(
            owner=self.user,
            name="All of Nach",
            track="nach",
            start_date=datetime.date(2026, 12, 6),
            timezone="America/New_York",
        )
        app = get_application_model().objects.create(
            name="Alexa",
            client_type="confidential",
            authorization_grant_type="authorization-code",
            redirect_uris="https://pitangui.amazon.com/api/skill/link/x",
        )
        get_access_token_model().objects.create(
            user=self.user,
            application=app,
            token="alexa-token-123",
            scope="read:progress",
            expires=timezone.now() + datetime.timedelta(hours=1),
        )

    def say(self, token: str = "") -> str:
        from tssite.reminders.api import Today

        public = Today([], False, "")
        with (
            mock.patch(
                "web.views.voice.verify_request",
                side_effect=lambda _h, b, _n, _f: json.loads(b),
            ),
            mock.patch("web.views.voice._public_today", return_value=public),
            mock.patch("web.views.voice._now", return_value=NOW),
        ):
            response = self.client.post(
                "/hooks/alexa/", alexa_body(token), content_type="application/json"
            )
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_unlinked_plays_the_public_schedule(self) -> None:
        with override_settings(ALEXA_LINKING_ENABLED=True):
            self.assertIn("no perek today", self.say())

    def test_linking_off_ignores_the_token(self) -> None:
        self.assertIn("no perek today", self.say("alexa-token-123"))

    @override_settings(ALEXA_LINKING_ENABLED=True)
    def test_a_linked_speaker_plays_my_today(self) -> None:
        said = self.say("alexa-token-123")
        self.assertIn("Yehoshua, perek 3", said)

    @override_settings(ALEXA_LINKING_ENABLED=True)
    def test_a_bad_token_falls_back_to_public(self) -> None:
        self.assertIn("no perek today", self.say("not-a-token"))

    @override_settings(ALEXA_LINKING_ENABLED=True, CONNECTOR_OAUTH_ENABLED=False)
    def test_needs_the_connector_oauth_too(self) -> None:
        self.assertIn("no perek today", self.say("alexa-token-123"))


SHABBAT = datetime.date(2026, 12, 12)


@override_settings(
    SHABBAT_READER_ENABLED=True,
    REMINDER_SITE_URL="https://www.example.com",
    REMINDER_FROM_EMAIL="Tanach Study <reminders@example.com>",
    **GOOGLE_ON,
)
class ReaderTableTests(TestCase):
    """Track D's שבת-table questions in Track E's weekly reader."""

    def setUp(self) -> None:
        source = ReaderSource.objects.create(
            key="alex-israel", name="Rabbi Alex Israel", status=Status.PUBLISHED
        )
        week = ReaderWeek.objects.create(shabbat=SHABBAT)
        ReaderItem.objects.create(
            week=week,
            source=source,
            title="The Parsha Discussion",
            url="https://w.example/1",
        )
        self.user = make_learner("noa")
        EmailAddress.objects.create(
            user=self.user, email=self.user.email, verified=True, primary=True
        )
        LearnerSettings.objects.create(user=self.user, timezone="America/New_York")
        self.subscription = ReaderSubscription.objects.create(
            user=self.user, enabled=True
        )
        found = week_for(SHABBAT)
        assert found is not None
        DiscussionPrompt.objects.create(
            parasha_slug=found.parashot[0][1],
            kind=DiscussionPrompt.Kind.SHABBAT_TABLE,
            status=Status.PUBLISHED,
            text_en="Why did Yosef tell his dream?",
            answer_en="He was young.",
        )
        DiscussionPrompt.objects.create(
            parasha_slug=found.parashot[0][1],
            kind=DiscussionPrompt.Kind.SHABBAT_TABLE,
            status=Status.DRAFT,
            text_en="A draft question",
        )

    def email_text(self) -> tuple[str, str]:
        piece = Piece(
            title="The Parsha Discussion",
            url="https://w.example/1",
            source="Rabbi Alex Israel",
            language="en",
            excerpt="",
            synopsis="",
            pdf_url="",
        )
        message = reader_email(self.subscription, SHABBAT, [piece])
        assert message is not None
        return str(message.body), str(message.alternatives[0][0])

    def test_off_without_discussion(self) -> None:
        body, _html = self.email_text()
        self.assertNotIn("Shabbat table", body)

    @override_settings(DISCUSSION_ENABLED=True)
    def test_published_questions_only(self) -> None:
        body, html = self.email_text()
        self.assertIn("For the Shabbat table", body)
        self.assertIn("Why did Yosef tell his dream?", body)
        self.assertIn("He was young.", html)
        self.assertNotIn("A draft question", body + html)


@override_settings(**CDN_STORAGE)
class PerekPracticeLinkTests(TestCase):
    """Reading practice (Track F) linked from the perek page."""

    def setUp(self) -> None:
        make_recording(section="shofetim", section_title="Shoftim", unit="6")

    def test_off_by_default(self) -> None:
        page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "/accounts/practice/")

    @override_settings(READING_PRACTICE_ENABLED=True)
    def test_on(self) -> None:
        page = self.client.get("/tanach-study/perakim/shofetim/6/")
        self.assertContains(page, 'href="/accounts/practice/shofetim/6/"')
        self.assertContains(page, "Practice reading this perek")


class FrontDoorLinkTests(TestCase):
    """Track A's top bar links to the new public pages only while they are on."""

    def keys(self) -> list[str]:
        links = door_context()["door_links"]
        assert isinstance(links, list)
        return [str(link["key"]) for link in links]

    def test_off_by_default(self) -> None:
        for key in ("ask", "quizzes", "games"):
            self.assertNotIn(key, self.keys())

    @override_settings(ASK_ENABLED=True, QUIZZES_ENABLED=True, GAMES_ENABLED=True)
    def test_each_with_its_flag(self) -> None:
        self.assertEqual(self.keys()[-3:], ["ask", "quizzes", "games"])
        page = self.client.get("/teachers/")
        self.assertContains(page, 'href="/ask/"')


class HebrewDraftStringsTests(TestCase):
    def test_dub_and_wiring_labels_are_in_the_hebrew_catalog(self) -> None:
        with translation.override("he"):
            self.assertEqual(
                gettext("Listen in another language:"), "האזינו בשפה אחרת:"
            )
            self.assertIn(
                "נבדק על ידי",
                gettext("AI-dubbed (%(language)s) · reviewed by <bdi>%(name)s</bdi>"),
            )
            self.assertEqual(gettext("From other teachers"), "ממורים נוספים")


class GenerateTopicsTests(TestCase):
    def test_a_sefaria_error_reply_stops_the_command(self) -> None:
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = (
            b'{"error": "Invalid language"}'
        )
        with (
            mock.patch("urllib.request.urlopen", return_value=reply),
            self.assertRaisesMessage(CommandError, "Invalid language"),
        ):
            generate_topics.fetch("ref-topic-links/Shoftim.6")

    def test_a_normal_reply_passes(self) -> None:
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b'[{"topic": "gideon"}]'
        with mock.patch("urllib.request.urlopen", return_value=reply):
            self.assertEqual(
                generate_topics.fetch("ref-topic-links/Shoftim.6"),
                [{"topic": "gideon"}],
            )
