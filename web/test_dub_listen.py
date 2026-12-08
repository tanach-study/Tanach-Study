"""Spec 79 on the perek page: published, reviewed dubs appear as a language
choice in the Listen rail, Spanish first, labelled; nothing else changes."""

import datetime

from django.test import TestCase, override_settings

from tssite.media.api import Dub, TeacherDubConsent, revoke_dub_consent
from tssite.people.api import Teacher
from tssite.testing import CDN_STORAGE, make_recording

PAGE = "/tanach-study/perakim/yehoshua/1/"
ON = override_settings(DUBBING_ENABLED=True, DUB_LANGUAGES="es,he", **CDN_STORAGE)


@ON
class DubListenTests(TestCase):
    def setUp(self) -> None:
        self.teacher = Teacher.objects.create(
            title="Rabbi", fname="Eli", lname="Mansour", short_bio="", long_bio=""
        )
        for language in ("es", "he"):
            TeacherDubConsent.objects.create(
                teacher=self.teacher,
                language=language,
                signed_on=datetime.date(2026, 12, 1),
            )
        self.recording = make_recording(unit="1", audio="a/1.mp3", teacher=self.teacher)

    def dub(
        self, language: str, status: str = "published", reviewer: str = "Sara Levi"
    ) -> Dub:
        return Dub.objects.create(
            source=self.recording,
            language=language,
            audio=f"dubs/{language}/1.mp3",
            provider="fake",
            status=status,
            reviewed_by=reviewer,
        )

    def page(self) -> str:
        return self.client.get(PAGE).content.decode()

    def test_published_dubs_spanish_first_and_labelled(self) -> None:
        self.dub("he")
        self.dub("es")
        html = self.page()
        self.assertIn("Listen in another language", html)
        rail = html[html.index("rail-dubs") :]
        self.assertLess(rail.index('lang="es"'), rail.index('lang="he"'))
        self.assertIn("AI-dubbed (Spanish) · reviewed by <bdi>Sara Levi</bdi>", html)
        self.assertIn('<span lang="he" dir="rtl">עברית</span>', html)
        self.assertIn("https://cdn.example.com/dubs/es/1.mp3", html)

    def test_drafts_unreviewed_and_revoked_are_hidden(self) -> None:
        self.dub("es", status="draft")
        self.dub("he", reviewer="")
        self.assertNotIn("Listen in another language", self.page())
        Dub.objects.all().delete()
        self.dub("es")
        revoke_dub_consent(self.teacher, "es", datetime.date(2026, 12, 9))
        self.assertNotIn("Listen in another language", self.page())

    def test_undubbed_and_off_unchanged(self) -> None:
        plain = self.page()
        self.assertNotIn("rail-dubs", plain)
        self.dub("es")
        with override_settings(DUBBING_ENABLED=False):
            self.assertEqual(self.page(), plain)
