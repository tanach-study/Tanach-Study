"""Spec 79's dubbing: consent first, a fake provider, the Torah-terms glossary,
review before publishing, revoking consent, the command and the admin."""

import datetime
import io
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from tssite.media.api import (
    Dub,
    DubError,
    FakeDubProvider,
    TeacherDubConsent,
    dub_glossary,
    dub_recording,
    mark_dub_reviewed,
    publish_dub,
    revoke_dub_consent,
)
from tssite.people.api import Teacher
from tssite.testing import GOOGLE_ON, make_recording

# Files are kept in memory: nothing is uploaded anywhere
MEMORY: dict[str, object] = {
    "STORAGES": {
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
}
ON = override_settings(
    DUBBING_ENABLED=True, DUB_LANGUAGES="es,he", **GOOGLE_ON, **MEMORY
)
D = datetime.date


def teacher(consent: tuple[str, ...] = ("es",)) -> Teacher:
    who = Teacher.objects.create(
        title="Rabbi",
        fname="Eli",
        lname="Mansour",
        short_bio="",
        long_bio="",
        tradition="sephardic",
    )
    for language in consent:
        TeacherDubConsent.objects.create(
            teacher=who, language=language, signed_on=D(2026, 12, 1)
        )
    return who


def audio(_recording: object) -> bytes:
    return b"ID3source"


@ON
class DubbingTests(TestCase):
    def setUp(self) -> None:
        self.teacher = teacher()
        self.recording = make_recording(teacher=self.teacher, audio="yehoshua/1.mp3")
        self.provider = FakeDubProvider()

    def test_glossary_keeps_torah_terms(self) -> None:
        self.assertEqual(dub_glossary("es")["Shabbat"], "Shabbat")
        self.assertEqual(dub_glossary("es")["Mishkan"], "Mishkan")
        self.assertEqual(dub_glossary("he")["Shabbat"], "שבת")

    def test_a_draft_needs_consent(self) -> None:
        with self.assertRaises(DubError):
            dub_recording(self.recording, "he", self.provider, audio)
        with self.assertRaises(DubError):
            dub_recording(self.recording, "fr", self.provider, audio)
        dub = dub_recording(self.recording, "es", self.provider, audio)
        self.assertEqual((dub.status, dub.provider), ("draft", "fake"))
        self.assertTrue(str(dub.audio.name).startswith("dubs/es/"))
        self.assertEqual(self.provider.calls, [("es", "Rabbi Eli Mansour")])

    def test_review_then_publish(self) -> None:
        dub = dub_recording(self.recording, "es", self.provider, audio)
        with self.assertRaises(DubError):
            publish_dub(dub)
        mark_dub_reviewed(dub, "Sara Levi")
        publish_dub(dub)
        dub.refresh_from_db()
        self.assertEqual((dub.status, dub.reviewed_by), ("published", "Sara Levi"))
        with self.assertRaises(DubError):  # published dubs aren't silently remade
            dub_recording(self.recording, "es", self.provider, audio)

    def test_revoking_consent_withdraws(self) -> None:
        dub = dub_recording(self.recording, "es", self.provider, audio)
        mark_dub_reviewed(dub, "Sara Levi")
        publish_dub(dub)
        self.assertEqual(revoke_dub_consent(self.teacher, "es", D(2026, 12, 9)), 1)
        dub.refresh_from_db()
        self.assertEqual(dub.status, "withdrawn")
        with self.assertRaises(DubError):
            dub_recording(self.recording, "es", self.provider, audio)

    def test_command(self) -> None:
        out = io.StringIO()
        with (
            mock.patch(
                "tssite.management.commands.dub_recording.provider",
                return_value=self.provider,
            ),
            mock.patch("tssite.management.commands.dub_recording.fetch_audio", audio),
        ):
            call_command(
                "dub_recording", str(self.recording.pk), "--language", "es", stdout=out
            )
            self.assertIn("Draft dub", out.getvalue())
            with self.assertRaises(CommandError):
                call_command(
                    "dub_recording",
                    str(self.recording.pk),
                    "--language",
                    "he",
                    stdout=out,
                )
        with self.assertRaises(CommandError):  # no provider is wired up (D-18)
            call_command("dub_recording", str(self.recording.pk), stdout=out)
        with override_settings(DUBBING_ENABLED=False), self.assertRaises(CommandError):
            call_command("dub_recording", str(self.recording.pk), stdout=out)

    def test_admin_actions(self) -> None:
        dub = dub_recording(self.recording, "es", self.provider, audio)
        staff = User.objects.create_superuser(
            "sara", "s@example.com", "pw", first_name="Sara", last_name="Levi"
        )
        self.client.force_login(staff)
        url = "/admin/tssite/dub/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"action": "publish", "_selected_action": [dub.pk]})
        dub.refresh_from_db()
        self.assertEqual(dub.status, "draft")
        self.client.post(url, {"action": "review", "_selected_action": [dub.pk]})
        self.client.post(url, {"action": "publish", "_selected_action": [dub.pk]})
        dub.refresh_from_db()
        self.assertEqual((dub.status, dub.reviewed_by), ("published", "Sara Levi"))
        self.assertEqual(self.client.get(f"{url}{dub.pk}/change/").status_code, 200)

    def test_undubbed_recordings_unchanged(self) -> None:
        self.assertFalse(Dub.objects.exists())
        self.assertEqual(self.recording.dubs.count(), 0)
