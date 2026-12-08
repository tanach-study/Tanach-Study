"""Picture suggestions and AI illustrations (spec 43). No network: a test that makes
a socket connection fails, and the only ranker is a fake defined here."""

import datetime
import json
import os
import socket
import struct
import tempfile
from collections.abc import Sequence
from contextlib import AbstractContextManager
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from tssite.images.api import (
    AcaiMatcher,
    AiMatcher,
    AiPicture,
    BadSource,
    Image,
    ImageSuggestion,
    ImageUse,
    LocalStore,
    MarbleLink,
    MarbleMatcher,
    NotAReviewer,
    PictureCard,
    Place,
    PlaceMatcher,
    PlaceMention,
    Ranked,
    add_ai_image,
    approve,
    check_policy,
    confirm_suggestions,
    ensure_reviewers_group,
    image_size,
    images_for_perek,
    propose,
    read_marble_links,
    reject_suggestions,
)
from tssite.library.api import Book
from tssite.test_images import make_book, make_staff
from tssite.testing import make_image, make_recording, make_use


def png(width: int = 640, height: int = 480) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x06\x00\x00\x00"
    )


def jpeg(width: int = 800, height: int = 600) -> bytes:
    return (
        b"\xff\xd8\xff\xe0\x00\x04\x00\x00\xff\xc0"
        + struct.pack(">H", 17)
        + b"\x08"
        + struct.pack(">HH", height, width)
        + b"\x03" * 12
    )


class FakeRanker:
    """Stands in for an AI service: answers from the pictures it is shown."""

    name = "fake-ranker"

    def __init__(self) -> None:
        self.asked: list[str] = []

    def rank(self, verse_text: str, pictures: Sequence[PictureCard]) -> list[Ranked]:
        self.asked.append(verse_text)
        return [
            Ranked(p.image_id, 0.8 - i * 0.1, "looks right")
            for i, p in enumerate(pictures)
        ]

    def estimate(self, calls: int, chars: int) -> float:
        return calls * chars * 0.000001


def no_network() -> AbstractContextManager[object]:
    return mock.patch.object(
        socket.socket, "connect", side_effect=AssertionError("network used")
    )


class SuggestBase(TestCase):
    def setUp(self) -> None:
        self.book: Book = make_book()
        self.winepress = make_image("gat", title_en="Winepress")
        make_use(self.winepress, self.book, 6, 11, word="גת")


class MarbleTests(SuggestBase):
    def write_links(self, links: list[dict[str, str]]) -> Path:
        folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(folder))
        path = Path(folder) / "marble.json"
        path.write_text(json.dumps({"links": links}), "utf-8")
        return path

    def test_links_become_suggestions_for_the_right_verses(self) -> None:
        links = read_marble_links(
            self.write_links(
                [
                    {"image": "gat", "passage": "Judges 6:12-13", "id": "M-77"},
                    {"image": "gone", "passage": "Judges 6:1"},
                    {"image": "gat", "passage": "not a passage"},
                ]
            )
        )
        matcher = MarbleMatcher(links)
        with no_network():
            report = propose([matcher])
        self.assertEqual(report.created, 2)
        self.assertEqual(
            sorted(ImageSuggestion.objects.values_list("chapter", "verse", "method")),
            [(6, 12, "marble"), (6, 13, "marble")],
        )
        suggestion = ImageSuggestion.objects.first()
        assert suggestion is not None
        self.assertEqual(suggestion.note, "MARBLE M-77")
        self.assertEqual(suggestion.score, 0.95)
        self.assertEqual(suggestion.status, "suggested")
        self.assertEqual(len(matcher.skipped), 2)

    def test_nothing_is_published_by_proposing(self) -> None:
        propose([MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:12")])])
        self.assertEqual(ImageUse.objects.filter(verse_start=12).count(), 0)
        self.assertEqual([p.verses for p in images_for_perek("shofetim", 6)], ["6:11"])

    def test_running_again_adds_nothing_and_dry_run_writes_nothing(self) -> None:
        link = MarbleLink(image="gat", passage="Judges 6:12")
        self.assertEqual(propose([MarbleMatcher([link])], dry_run=True).created, 1)
        self.assertEqual(ImageSuggestion.objects.count(), 0)
        propose([MarbleMatcher([link])])
        again = propose([MarbleMatcher([link])])
        self.assertEqual((again.created, again.already_suggested), (0, 1))

    def test_a_verse_that_already_has_the_picture_is_not_suggested(self) -> None:
        report = propose(
            [MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:11")])]
        )
        self.assertEqual((report.created, report.already_used), (0, 1))


class DecisionTests(SuggestBase):
    def setUp(self) -> None:
        super().setUp()
        self.user = make_staff("sam")
        propose([MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:12-13")])])

    def test_confirming_makes_a_confirmed_use_and_rejecting_is_remembered(self) -> None:
        first, second = ImageSuggestion.objects.order_by("verse")
        self.assertEqual(confirm_suggestions([first], self.user).done, 1)
        self.assertEqual(reject_suggestions([second], self.user).done, 1)
        use = ImageUse.objects.get(verse_start=12)
        self.assertEqual((use.status, use.confirmed_by), ("confirmed", self.user))
        first.refresh_from_db()
        self.assertEqual((first.status, first.decided_by), ("confirmed", self.user))
        self.assertFalse(ImageUse.objects.filter(verse_start=13).exists())
        # the rejected pair never comes back, from any matcher
        again = propose(
            [
                MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:13")]),
                self.fake_other_method(),
            ]
        )
        self.assertEqual(again.created, 0)
        self.assertEqual(again.rejected_before, 2)
        self.assertEqual(ImageSuggestion.objects.filter(verse=13).count(), 1)

    def fake_other_method(self) -> MarbleMatcher:
        class Other(MarbleMatcher):
            method = "acai"

        return Other([MarbleLink(image="gat", passage="Judges 6:13")])

    def test_a_confirmed_use_shows_only_with_an_approved_picture(self) -> None:
        confirm_suggestions(ImageSuggestion.objects.all(), self.user)
        (shown,) = images_for_perek("shofetim", 6)
        self.assertEqual(shown.verses, "6:11, 12, 13")
        pending = make_image(
            "other", review_status=Image.ReviewStatus.PENDING, title_en="Not yet"
        )
        make_use(pending, self.book, 6, 20, status=ImageUse.Status.SUGGESTED)
        self.assertEqual(len(images_for_perek("shofetim", 6)), 1)

    def test_deciding_twice_does_nothing(self) -> None:
        suggestion = ImageSuggestion.objects.first()
        assert suggestion is not None
        confirm_suggestions([suggestion], self.user)
        result = reject_suggestions([suggestion], self.user)
        self.assertEqual((result.done, result.already_decided), (0, 1))

    def test_a_sensitive_picture_can_only_be_confirmed_by_a_reviewer(self) -> None:
        self.winepress.sensitive = True
        self.winepress.save()
        suggestions = list(ImageSuggestion.objects.all())
        self.assertEqual(confirm_suggestions(suggestions, self.user).not_allowed, 2)
        reviewer = make_staff("rav", reviewer=True)
        self.assertEqual(confirm_suggestions(suggestions, reviewer).done, 2)


class AcaiAndPlaceTests(SuggestBase):
    def test_a_realia_word_finds_its_picture_in_other_pesukim(self) -> None:
        joel = make_recording(
            division="tere_assar", section="yoel", unit="4"
        ).part.unit.book
        with no_network():
            report = propose([AcaiMatcher([self.book, joel])])
        found = set(
            ImageSuggestion.objects.values_list(
                "book__slug", "chapter", "verse", "method"
            )
        )
        self.assertIn(("yoel", 4, 13, "acai"), found)
        self.assertNotIn(("shofetim", 6, 11, "acai"), found)
        self.assertEqual(report.by_method["acai"], len(found))
        note = ImageSuggestion.objects.get(book=joel, verse=13).note
        self.assertIn("גת", note)

    def test_an_image_with_no_word_use_gives_no_acai_suggestions(self) -> None:
        ImageUse.objects.update(word="")
        self.assertEqual(propose([AcaiMatcher([self.book])]).created, 0)

    def test_a_place_with_a_picture_is_suggested_where_it_is_named(self) -> None:
        place = Place.objects.create(
            slug="ophrah",
            name_en="Ophrah",
            lat=32.0,
            lon=35.0,
            confidence=900,
            image=self.winepress,
        )
        PlaceMention.objects.create(place=place, book=self.book, chapter=6, verse=24)
        weak = Place.objects.create(
            slug="weak",
            name_en="Weak",
            lat=32.0,
            lon=35.0,
            confidence=100,
            image=self.winepress,
        )
        PlaceMention.objects.create(place=weak, book=self.book, chapter=6, verse=25)
        propose([PlaceMatcher()])
        (suggestion,) = ImageSuggestion.objects.all()
        self.assertEqual((suggestion.verse, suggestion.method), (24, "openbible"))
        self.assertIn("Ophrah", suggestion.note)


class RankerTests(SuggestBase):
    def test_the_ranker_is_called_at_most_limit_times_and_makes_only_suggestions(
        self,
    ) -> None:
        ranker = FakeRanker()
        matcher = AiMatcher(ranker, [(self.book, 6, n) for n in range(10, 20)], limit=3)
        with no_network():
            report = propose([matcher])
        self.assertEqual(matcher.calls, 3)
        self.assertEqual(len(ranker.asked), 3)
        self.assertEqual(
            report.by_method, {"ai": 2}
        )  # verse 11 already has its picture
        self.assertEqual(ImageSuggestion.objects.filter(method="ai").count(), 2)
        self.assertEqual(ImageUse.objects.filter(status="confirmed").count(), 1)

    def test_ai_pictures_are_never_offered_to_the_ranker(self) -> None:
        make_image("ai-one", kind="ai", sensitive=True)
        cards = AiMatcher(FakeRanker(), [], limit=1).cards()
        self.assertEqual([c.title for c in cards], ["Winepress"])


class CommandTests(SuggestBase):
    def run_command(self, *args: str) -> str:
        out = StringIO()
        call_command("suggest_images", *args, stdout=out)
        return out.getvalue()

    def test_it_refuses_while_the_flag_is_off(self) -> None:
        with self.assertRaisesRegex(CommandError, "off"):
            self.run_command("--places")

    @override_settings(PICTURE_SUGGESTIONS_ENABLED=True)
    def test_a_dry_run_counts_and_writes_nothing(self) -> None:
        place = Place.objects.create(
            slug="p",
            name_en="P",
            lat=1.0,
            lon=1.0,
            confidence=900,
            image=self.winepress,
        )
        PlaceMention.objects.create(place=place, book=self.book, chapter=6, verse=30)
        text = self.run_command("--places", "--dry-run")
        self.assertIn("Would suggest 1", text)
        self.assertEqual(ImageSuggestion.objects.count(), 0)
        self.assertIn("Suggested 1", self.run_command("--places"))

    @override_settings(PICTURE_SUGGESTIONS_ENABLED=True)
    def test_a_matcher_must_be_chosen(self) -> None:
        with self.assertRaisesRegex(CommandError, "at least one"):
            self.run_command()

    @override_settings(PICTURE_SUGGESTIONS_ENABLED=True)
    def test_the_ranker_never_runs_in_ci_and_needs_a_budget(self) -> None:
        with (
            mock.patch.dict(os.environ, {"CI": "true"}),
            self.assertRaisesRegex(CommandError, "CI"),
        ):
            self.run_command(
                "--ranker",
                "x:y",
                "--book",
                "shofetim",
                "--chapter",
                "6",
                "--limit",
                "5",
            )
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CI", None)
            with self.assertRaisesRegex(CommandError, "--limit"):
                self.run_command(
                    "--ranker", "x:y", "--book", "shofetim", "--chapter", "6"
                )
            with self.assertRaisesRegex(CommandError, "--book"):
                self.run_command("--ranker", "x:y", "--limit", "5")
            with self.assertRaisesRegex(CommandError, "Cannot load"):
                self.run_command(
                    "--ranker",
                    "nonexistent.module:make",
                    "--book",
                    "shofetim",
                    "--chapter",
                    "6",
                    "--limit",
                    "5",
                )

    @override_settings(PICTURE_SUGGESTIONS_ENABLED=True)
    def test_a_ranker_run_prints_its_estimate_first(self) -> None:
        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch(
                "tssite.management.commands.suggest_images.load_ranker",
                return_value=FakeRanker(),
            ),
        ):
            os.environ.pop("CI", None)
            text = self.run_command(
                "--ranker",
                "x:y",
                "--book",
                "shofetim",
                "--chapter",
                "6",
                "--limit",
                "4",
            )
        self.assertIn("up to 4 calls, estimated $0.01", text)
        self.assertIn("fake-ranker", text)


class AdminActionTests(SuggestBase):
    def setUp(self) -> None:
        super().setUp()
        propose([MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:12-13")])])
        self.admin = User.objects.create_superuser("root", "r@example.com", "pw")
        self.client.force_login(self.admin)
        self.url = reverse("admin:tssite_imagesuggestion_changelist")

    def act(self, action: str) -> str:
        ids = list(ImageSuggestion.objects.values_list("pk", flat=True))
        response = self.client.post(
            self.url, {"action": action, "_selected_action": ids}, follow=True
        )
        return response.content.decode()

    def test_bulk_confirm(self) -> None:
        self.assertIn("2 suggestion(s) confirmed", self.act("confirm_selected"))
        self.assertEqual(ImageUse.objects.filter(status="confirmed").count(), 3)

    def test_bulk_reject_is_remembered(self) -> None:
        self.assertIn("2 suggestion(s) rejected", self.act("reject_selected"))
        self.assertEqual(ImageUse.objects.count(), 1)
        again = propose(
            [MarbleMatcher([MarbleLink(image="gat", passage="Judges 6:12-13")])]
        )
        self.assertEqual(again.created, 0)

    def test_a_non_reviewer_cannot_confirm_a_sensitive_picture(self) -> None:
        self.winepress.sensitive = True
        self.winepress.save()
        text = self.act("confirm_selected")
        self.assertIn("0 suggestion(s) confirmed", text)
        self.assertIn("left for a reviewer", text)
        self.assertEqual(ImageUse.objects.count(), 1)


class AiImageTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.store = LocalStore(Path(self.root.name))

    def picture(self, **fields: object) -> AiPicture:
        values: dict[str, object] = {
            "data": png(),
            "title": "A winepress at harvest",
            "prompt": "A rock-cut winepress at sunset, no people",
            "model": "SomeTool v3",
            "made_on": datetime.date(2026, 12, 1),
        }
        values.update(fields)
        return AiPicture(**values)  # type: ignore[arg-type]

    def test_the_record_keeps_the_prompt_tool_and_date_and_is_pending_and_sensitive(
        self,
    ) -> None:
        with no_network():
            image = add_ai_image(self.picture(), self.store, passages=["Judges 6:11"])
        self.assertEqual(image.kind, "ai")
        self.assertTrue(image.sensitive)
        self.assertEqual(image.review_status, Image.ReviewStatus.PENDING)
        self.assertEqual(
            (image.ai_model, image.ai_made_on, image.ai_prompt[:6]),
            ("SomeTool v3", datetime.date(2026, 12, 1), "A rock"),
        )
        self.assertEqual((image.width, image.height), (640, 480))
        self.assertTrue(self.store.exists(image.cdn_key))
        self.assertEqual(image.rav_flag_type, "")
        self.assertEqual(ImageUse.objects.get().status, "suggested")

    def test_it_cannot_publish_without_a_reviewer(self) -> None:
        image = add_ai_image(self.picture(), self.store, passages=["Judges 6:11"])
        ImageUse.objects.update(status="confirmed")
        self.assertEqual(images_for_perek("shofetim", 6), [])
        staff = make_staff("sam")
        with self.assertRaises(NotAReviewer):
            approve(image, staff)
        superuser = User.objects.create_superuser("root", "r@example.com", "pw")
        with self.assertRaises(NotAReviewer):
            approve(image, superuser)
        reviewer = make_staff("rav", reviewer=True)
        approve(image, reviewer)
        (shown,) = images_for_perek("shofetim", 6)
        self.assertEqual(shown.kind, "ai")

    def test_ai_pictures_show_after_real_photos_and_say_so(self) -> None:
        image = add_ai_image(self.picture(), self.store, passages=["Judges 6:11"])
        approve(image, make_staff("rav", reviewer=True))
        ImageUse.objects.update(status="confirmed")
        make_use(make_image("photo"), self.book, 6, 30)
        kinds = [p.kind for p in images_for_perek("shofetim", 6)]
        self.assertEqual(kinds, ["photo", "ai"])

    def test_a_picture_without_its_prompt_tool_or_title_is_refused(self) -> None:
        for field in ("prompt", "model", "title"):
            with self.subTest(field), self.assertRaises(BadSource):
                add_ai_image(self.picture(**{field: " "}), self.store)
        with self.assertRaises(BadSource):
            add_ai_image(self.picture(data=b"GIF89a"), self.store)
        self.assertEqual(Image.objects.count(), 0)

    def test_the_same_picture_is_not_added_twice(self) -> None:
        add_ai_image(self.picture(), self.store)
        with self.assertRaises(BadSource):
            add_ai_image(self.picture(), self.store)

    def test_the_mikdash_and_faces_are_flagged_for_the_rav(self) -> None:
        image = add_ai_image(
            self.picture(title="The Beit HaMikdash", prompt="Moses before the menorah"),
            self.store,
        )
        self.assertEqual(image.rav_flag_type, "ai-policy")
        self.assertIn("Mikdash", image.rav_flag_note)
        self.assertIn("prophet or forefather", image.rav_flag_note)
        self.assertTrue(image.is_flagged)

    def test_the_hebrew_words_are_checked_too(self) -> None:
        self.assertTrue(check_policy("בית המקדש"))
        self.assertTrue(check_policy("משה רבנו"))
        self.assertEqual(check_policy("A winepress at harvest"), [])

    def test_the_command_needs_the_flag_and_makes_no_ai_call(self) -> None:
        path = Path(self.root.name) / "p.png"
        path.write_bytes(png())
        args = [
            str(path), "--title", "Gat", "--prompt", "p", "--model", "m",
            "--made-on", "2026-12-01", "--use", "Judges 6:11",
            "--storage-root", self.root.name,
        ]  # fmt: skip
        with self.assertRaisesRegex(CommandError, "off"):
            call_command("add_ai_image", *args)
        out = StringIO()
        with self.settings(PICTURE_SUGGESTIONS_ENABLED=True), no_network():
            call_command("add_ai_image", *args, stdout=out)
        self.assertIn("pending, needs a reviewer", out.getvalue())
        self.assertTrue(Image.objects.get().sensitive)
        ensure_reviewers_group()


class ImageSizeTests(SimpleTestCase):
    def test_png_and_jpeg_headers(self) -> None:
        self.assertEqual(image_size(png(1000, 500)), (1000, 500))
        self.assertEqual(image_size(jpeg(800, 600)), (800, 600))
        with self.assertRaises(BadSource):
            image_size(b"not a picture")
