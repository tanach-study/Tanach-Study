"""The image library: models, review rules, queries, credits, the importer, the admin."""

import json
import tempfile
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.images import review
from tssite.images.api import (
    REVIEWERS_GROUP,
    Image,
    ImageUse,
    ImportProblems,
    LocalStore,
    NotAReviewer,
    credit_entries,
    credit_line,
    ensure_reviewers_group,
    image_url,
    images_for_perek,
    import_pilot,
    public_images,
    safe_url,
)
from tssite.library.api import Book
from tssite.testing import make_image, make_recording, make_use

CORPORA = ("neviim_rishonim",)


def make_book(slug: str = "shofetim", title: str = "Shofetim") -> Book:
    return make_recording(section=slug, section_title=title, unit="6").part.unit.book


def make_staff(name: str = "staff", *, reviewer: bool = False) -> User:
    user = User.objects.create_user(name, f"{name}@example.com", "pw", is_staff=True)
    if reviewer:
        user.groups.add(ensure_reviewers_group())
    return user


class ModelTests(TestCase):
    def test_a_sensitive_picture_cannot_be_approved_without_a_review_time(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_image("x", sensitive=True, reviewed=False)

    def test_a_new_picture_is_pending_by_default(self) -> None:
        image = Image.objects.create(cdn_key="assets/images/x.jpg", licence="PD")
        self.assertEqual(image.review_status, Image.ReviewStatus.PENDING)
        self.assertFalse(image.sensitive)

    def test_the_reviewers_group_exists_and_can_use_the_picture_admin(self) -> None:
        group = Group.objects.get(name=REVIEWERS_GROUP)
        codenames = set(group.permissions.values_list("codename", flat=True))
        self.assertIn("change_image", codenames)
        self.assertIn("view_imageuse", codenames)
        self.assertTrue(Permission.objects.filter(codename="change_image").exists())


class ReviewTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()
        self.staff = make_staff()
        self.rav = make_staff("rav", reviewer=True)

    def pending(self, *, sensitive: bool = False) -> Image:
        image = make_image(
            review_status=Image.ReviewStatus.PENDING, sensitive=sensitive
        )
        make_use(image, self.book, status=ImageUse.Status.SUGGESTED)
        return image

    def test_staff_approve_an_ordinary_picture_and_its_uses_are_confirmed(self) -> None:
        image = self.pending()
        review.approve(image, self.staff, "looks right")
        image.refresh_from_db()
        self.assertEqual(image.review_status, Image.ReviewStatus.APPROVED)
        self.assertEqual(image.reviewed_by, self.staff)
        self.assertIsNotNone(image.reviewed_at)
        self.assertEqual(image.review_note, "looks right")
        self.assertEqual(image.uses.get().status, ImageUse.Status.CONFIRMED)

    def test_a_non_reviewer_cannot_approve_a_sensitive_picture(self) -> None:
        image = self.pending(sensitive=True)
        with self.assertRaises(NotAReviewer):
            review.approve(image, self.staff)
        image.refresh_from_db()
        self.assertEqual(image.review_status, Image.ReviewStatus.PENDING)
        self.assertEqual(image.uses.get().status, ImageUse.Status.SUGGESTED)
        self.assertFalse(public_images().exists())

    def test_a_reviewer_can_approve_a_sensitive_picture(self) -> None:
        image = self.pending(sensitive=True)
        review.approve(image, self.rav)
        self.assertTrue(public_images().filter(pk=image.pk).exists())

    def test_someone_who_is_not_staff_cannot_approve_or_reject(self) -> None:
        visitor = User.objects.create_user("visitor", "v@example.com", "pw")
        image = self.pending()
        with self.assertRaises(PermissionDenied):
            review.approve(image, visitor)
        with self.assertRaises(PermissionDenied):
            review.reject(image, visitor)

    def test_a_reviewer_who_is_not_staff_still_cannot_approve(self) -> None:
        rav = User.objects.create_user("rav2", "r@example.com", "pw")
        rav.groups.add(ensure_reviewers_group())
        self.assertFalse(review.can_approve(rav, self.pending(sensitive=True)))

    def test_an_inactive_reviewer_cannot_approve(self) -> None:
        self.rav.is_active = False
        self.rav.save()
        self.assertFalse(review.can_approve(self.rav, self.pending(sensitive=True)))

    def test_reject_rejects_the_picture_and_its_uses(self) -> None:
        image = self.pending()
        review.reject(image, self.staff, "blurry")
        image.refresh_from_db()
        self.assertEqual(image.review_status, Image.ReviewStatus.REJECTED)
        self.assertEqual(image.uses.get().status, ImageUse.Status.REJECTED)
        self.assertFalse(public_images().exists())

    def test_sending_a_picture_back_hides_it_again(self) -> None:
        image = self.pending()
        review.approve(image, self.staff)
        review.reset_to_pending(image, "licence changed")
        image.refresh_from_db()
        self.assertEqual(image.review_status, Image.ReviewStatus.PENDING)
        self.assertIsNone(image.reviewed_at)
        self.assertEqual(image.uses.get().status, ImageUse.Status.SUGGESTED)


class QueryTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()

    def refs(self, chapter: int = 6, *, preview: bool = False) -> list[str]:
        pictures = images_for_perek(
            "shofetim", chapter, corpora=CORPORA, preview=preview
        )
        return [str(p.id) for p in pictures]

    def test_the_public_list_has_only_approved_pictures_with_confirmed_uses(
        self,
    ) -> None:
        shown = make_image("shown")
        make_use(shown, self.book)
        pending = make_image("pending", review_status=Image.ReviewStatus.PENDING)
        make_use(pending, self.book, status=ImageUse.Status.SUGGESTED)
        rejected = make_image("rejected", review_status=Image.ReviewStatus.REJECTED)
        make_use(rejected, self.book, status=ImageUse.Status.REJECTED)
        unconfirmed = make_image("unconfirmed")
        make_use(unconfirmed, self.book, status=ImageUse.Status.SUGGESTED)
        self.assertEqual(self.refs(), [str(shown.id)])

    def test_an_approved_sensitive_picture_needs_a_recorded_reviewer(self) -> None:
        # Approved and time-stamped, but not by anyone: the page still hides it
        sneaky = make_image("sneaky", sensitive=True)
        make_use(sneaky, self.book)
        self.assertEqual(self.refs(), [])
        sneaky.reviewed_by = make_staff("rav", reviewer=True)
        sneaky.save()
        self.assertEqual(self.refs(), [str(sneaky.id)])

    def test_a_pasuk_in_another_perek_is_not_listed(self) -> None:
        make_use(make_image("elsewhere"), self.book, chapter=7)
        self.assertEqual(self.refs(6), [])
        self.assertEqual(len(self.refs(7)), 1)

    def test_preview_adds_pending_pictures_with_their_flags_but_not_rejected_ones(
        self,
    ) -> None:
        make_use(make_image("ok"), self.book, sort=2)
        flagged = make_image(
            "flagged",
            review_status=Image.ReviewStatus.PENDING,
            sensitive=True,
            rav_flag_type="idolatry",
            rav_flag_note="Rav to approve",
        )
        make_use(flagged, self.book, status=ImageUse.Status.SUGGESTED, sort=1)
        rejected = make_image("no", review_status=Image.ReviewStatus.REJECTED)
        make_use(rejected, self.book, status=ImageUse.Status.SUGGESTED)
        pictures = images_for_perek("shofetim", 6, preview=True)
        self.assertEqual([p.review_status for p in pictures], ["pending", "approved"])
        self.assertEqual(pictures[0].flag_type, "idolatry")
        self.assertEqual(pictures[0].flag_note, "Rav to approve")
        self.assertTrue(pictures[0].sensitive)

    def test_public_pictures_never_carry_review_details(self) -> None:
        image = make_image(
            "cleared",
            sensitive=True,
            rav_flag_type="idolatry",
            rav_flag_note="Rav said yes",
            reviewed_by=make_staff("rav", reviewer=True),
        )
        make_use(image, self.book)
        (picture,) = images_for_perek("shofetim", 6)
        self.assertEqual(
            (picture.flag_type, picture.flag_note, picture.review_status), ("", "", "")
        )
        self.assertFalse(picture.sensitive)

    def test_one_picture_shows_once_with_all_its_passages(self) -> None:
        image = make_image("two")
        make_use(image, self.book, verse_start=37)
        make_use(image, self.book, verse_start=11, verse_end=13)
        (picture,) = images_for_perek("shofetim", 6)
        self.assertEqual(picture.verses, "6:11\u201313, 37")
        self.assertEqual(picture.verse_numbers, (11, 12, 13, 37))

    def test_ai_images_come_after_real_photos(self) -> None:
        ai = make_image(
            "ai",
            kind="ai",
            sensitive=True,
            reviewed_by=make_staff("rav", reviewer=True),
        )
        photo = make_image("photo")
        make_use(ai, self.book, sort=1)
        make_use(photo, self.book, sort=2)
        kinds = [p.kind for p in images_for_perek("shofetim", 6)]
        self.assertEqual(kinds, ["photo", "ai"])

    def test_alt_text_is_the_caption_then_the_title(self) -> None:
        image = make_image("alt", title_en="Title")
        make_use(image, self.book, caption_en="Gideon threshes wheat")
        make_use(make_image("alt2", title_en=""), self.book, verse_start=20)
        alts = [p.alt for p in images_for_perek("shofetim", 6)]
        self.assertEqual(alts, ["Gideon threshes wheat", "Photo for 6:20"])

    def test_pictures_use_the_thumbnail_in_the_strip(self) -> None:
        make_use(make_image("t"), self.book)
        (picture,) = images_for_perek("shofetim", 6)
        self.assertIn("thumbs/t.jpg", picture.thumb_url)
        self.assertNotIn("thumbs", picture.url)
        self.assertEqual((picture.thumb_width, picture.thumb_height), (480, 320))

    def test_a_picture_without_a_thumbnail_uses_the_full_file(self) -> None:
        make_use(
            make_image("full", thumb_cdn_key="", thumb_width=0, thumb_height=0),
            self.book,
        )
        (picture,) = images_for_perek("shofetim", 6)
        self.assertEqual(picture.thumb_url, picture.url)
        self.assertEqual(picture.thumb_width, 1600)

    def test_only_nach_books_match_the_slug(self) -> None:
        other = make_recording(division="mishna", section="shofetim", unit="6")
        make_use(make_image("m"), other.part.unit.book)
        self.assertEqual(images_for_perek("shofetim", 6), [])

    def test_credit_entries_list_each_public_picture_once_with_where_it_is_used(
        self,
    ) -> None:
        image = make_image("c1")
        make_use(image, self.book, verse_start=11)
        make_use(image, self.book, chapter=7, verse_start=2)
        make_use(
            make_image("hidden", review_status=Image.ReviewStatus.PENDING), self.book
        )
        (entry,) = credit_entries()
        self.assertEqual(entry.credit.author, "Tombah")
        self.assertEqual(
            [(p.book_title, p.chapter, p.verses) for p in entry.places],
            [("Shofetim", 6, "6:11"), ("Shofetim", 7, "7:2")],
        )


@override_settings(LOCAL_CDN_ROOT="", CDN_BASE_URL="https://cdn.example.com")
class StorageUrlTests(SimpleTestCase):
    def test_production_urls_are_on_the_cdn(self) -> None:
        self.assertEqual(
            image_url("assets/images/a.jpg"),
            "https://cdn.example.com/assets/images/a.jpg",
        )
        self.assertEqual(image_url(""), "")

    @override_settings(LOCAL_CDN_ROOT="/tmp/x", LOCAL_CDN_URL="/local-cdn")
    def test_development_urls_are_local(self) -> None:
        self.assertEqual(
            image_url("assets/images/a.jpg"), "/local-cdn/assets/images/a.jpg"
        )

    def test_the_local_store_will_not_write_outside_its_folder(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = LocalStore(Path(folder))
            store.put("assets/images/a.jpg", b"x")
            self.assertTrue(store.exists("assets/images/a.jpg"))
            with self.assertRaises(ValueError):
                store.put("../escape.jpg", b"x")


class CreditTests(TestCase):
    def test_the_credit_line_has_author_licence_source_and_adaptation(self) -> None:
        image = make_image("cr", adaptation_note="Cropped from stereograph")
        line = credit_line(image)
        self.assertEqual(
            line.text,
            "Tombah \u00b7 CC BY-SA 4.0 \u00b7 Wikimedia Commons (Cropped from stereograph)",
        )
        self.assertEqual(
            line.licence_url, "https://creativecommons.org/licenses/by-sa/4.0/"
        )

    def test_a_missing_author_is_said_plainly(self) -> None:
        self.assertEqual(
            credit_line(make_image("n", author="")).author, "Unknown author"
        )

    def test_only_web_addresses_become_links(self) -> None:
        self.assertEqual(safe_url("javascript:alert(1)"), "")
        self.assertEqual(safe_url("data:text/html,x"), "")
        self.assertEqual(safe_url("//evil.example/x"), "")
        self.assertEqual(safe_url("https://example.org/a"), "https://example.org/a")
        image = make_image("bad", source_url="javascript:alert(1)")
        self.assertEqual(credit_line(image).source_url, "")


def pilot(folder: Path, **overrides: object) -> Path:
    """Write a two-picture pilot (one flagged) and its files into `folder`."""
    (folder / "images").mkdir()
    (folder / "thumbs").mkdir()
    for name in ("a.jpg", "b.jpg"):
        (folder / "images" / name).write_bytes(b"full-" + name.encode())
        (folder / "thumbs" / name).write_bytes(b"thumb-" + name.encode())
    base: dict[str, object] = {
        "licence": "CC-BY-SA-4.0",
        "licence_name": "CC BY-SA 4.0",
        "licence_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "author": "Tombah",
        "source_name": "Wikimedia Commons",
        "source_url": "https://commons.wikimedia.org/wiki/File:A.jpg",
        "width": 1600,
        "height": 1000,
        "thumb_width": 480,
        "thumb_height": 300,
        "kind": "photo",
        "review_status": "approved",
        "sensitive": False,
        "rav_flag": None,
    }
    images = [
        {
            **base,
            "id": "p-1",
            "cdn_key": "assets/images/see-it/p/a.jpg",
            "file": "images/a.jpg",
            "thumb_file": "thumbs/a.jpg",
            "title_en": "A",
            **overrides,
        },
        {
            **base,
            "id": "p-2",
            "cdn_key": "assets/images/see-it/p/b.jpg",
            "file": "images/b.jpg",
            "title_en": "B",
            "rav_flag": {"type": "idolatry", "note": "Rav to approve"},
            "cropped_from_stereograph": True,
        },
    ]
    uses = [
        {
            "image": "p-1",
            "book": "Judges",
            "chapter": 6,
            "verse_start": 11,
            "verse_end": 11,
            "caption_en": "A caption",
            "sort": 1,
            "status": "confirmed",
        },
        {
            "image": "p-2",
            "book": "Judges",
            "chapter": 2,
            "verse_start": 13,
            "verse_end": 13,
            "word": "בעל",
            "why": "Because",
            "sort": 2,
        },
    ]
    path = folder / "pilot.json"
    path.write_text(json.dumps({"images": images, "uses": uses}), encoding="utf-8")
    return path


class ImporterTests(TestCase):
    def setUp(self) -> None:
        make_book()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "set"
        self.folder.mkdir()
        self.store = LocalStore(Path(self.tmp.name) / "cdn")

    def test_everything_arrives_pending_and_suggested_whatever_the_file_says(
        self,
    ) -> None:
        report = import_pilot(pilot(self.folder), self.store)
        self.assertEqual((report.images_created, report.uses_created), (2, 2))
        self.assertEqual(
            set(Image.objects.values_list("review_status", flat=True)), {"pending"}
        )
        self.assertEqual(
            set(ImageUse.objects.values_list("status", flat=True)), {"suggested"}
        )
        self.assertFalse(public_images().exists())

    def test_credit_flags_and_notes_are_kept(self) -> None:
        import_pilot(pilot(self.folder), self.store)
        flagged = Image.objects.get(ref="p-2")
        self.assertTrue(flagged.sensitive)
        self.assertEqual(flagged.rav_flag_type, "idolatry")
        self.assertEqual(flagged.rav_flag_note, "Rav to approve")
        self.assertEqual(flagged.adaptation_note, "Cropped from stereograph")
        plain = Image.objects.get(ref="p-1")
        self.assertFalse(plain.sensitive)
        self.assertEqual(plain.author, "Tombah")
        self.assertEqual(plain.licence, Image.Licence.CC_BY_SA_4_0)

    def test_uses_are_attached_to_the_right_book_and_pasuk(self) -> None:
        import_pilot(pilot(self.folder), self.store)
        use = ImageUse.objects.get(image__ref="p-1")
        self.assertEqual(
            (use.book.slug, use.chapter, use.verse_start), ("shofetim", 6, 11)
        )
        self.assertEqual(ImageUse.objects.get(image__ref="p-2").word, "בעל")

    def test_files_and_thumbnails_are_stored_under_their_keys(self) -> None:
        report = import_pilot(pilot(self.folder), self.store)
        self.assertEqual((report.files_uploaded, report.thumbs_uploaded), (3, 1))
        self.assertTrue(self.store.exists("assets/images/see-it/p/a.jpg"))
        self.assertTrue(self.store.exists("assets/images/see-it/p/thumbs/a.jpg"))
        image = Image.objects.get(ref="p-1")
        self.assertEqual(image.thumb_cdn_key, "assets/images/see-it/p/thumbs/a.jpg")
        self.assertEqual(Image.objects.get(ref="p-2").thumb_cdn_key, "")

    def test_importing_again_changes_nothing(self) -> None:
        path = pilot(self.folder)
        import_pilot(path, self.store)
        report = import_pilot(path, self.store)
        self.assertEqual(
            (
                report.images_created,
                report.images_updated,
                report.uses_created,
                report.uses_updated,
                report.files_uploaded,
            ),
            (0, 0, 0, 0, 0),
        )
        self.assertEqual(report.files_kept, 3)
        self.assertEqual(Image.objects.count(), 2)
        self.assertEqual(ImageUse.objects.count(), 2)

    def test_importing_again_keeps_a_review_decision(self) -> None:
        path = pilot(self.folder)
        import_pilot(path, self.store)
        review.approve(Image.objects.get(ref="p-1"), make_staff())
        report = import_pilot(path, self.store)
        self.assertEqual(report.images_sent_back, [])
        self.assertEqual(Image.objects.get(ref="p-1").review_status, "approved")
        self.assertEqual(ImageUse.objects.get(image__ref="p-1").status, "confirmed")

    def test_a_changed_licence_sends_an_approved_picture_back(self) -> None:
        import_pilot(pilot(self.folder), self.store)
        review.approve(Image.objects.get(ref="p-1"), make_staff())
        folder = Path(self.tmp.name) / "again"
        folder.mkdir()
        report = import_pilot(
            pilot(folder, licence="CC-BY-4.0", licence_name="CC BY 4.0"), self.store
        )
        self.assertEqual(report.images_sent_back, ["p-1"])
        image = Image.objects.get(ref="p-1")
        self.assertEqual(image.review_status, "pending")
        self.assertEqual(image.licence, "CC-BY-4.0")
        self.assertFalse(public_images().exists())

    def test_a_changed_caption_updates_the_use_but_not_its_status(self) -> None:
        path = pilot(self.folder)
        import_pilot(path, self.store)
        review.approve(Image.objects.get(ref="p-1"), make_staff())
        data = json.loads(path.read_text(encoding="utf-8"))
        data["uses"][0]["caption_en"] = "A better caption"
        path.write_text(json.dumps(data), encoding="utf-8")
        report = import_pilot(path, self.store)
        self.assertEqual(report.uses_updated, 1)
        use = ImageUse.objects.get(image__ref="p-1")
        self.assertEqual(
            (use.caption_en, use.status), ("A better caption", "confirmed")
        )

    def test_ai_pictures_are_sensitive(self) -> None:
        import_pilot(pilot(self.folder, kind="ai"), self.store)
        self.assertTrue(Image.objects.get(ref="p-1").sensitive)

    def test_dry_run_writes_nothing(self) -> None:
        report = import_pilot(pilot(self.folder), self.store, dry_run=True)
        self.assertEqual(report.images_created, 2)
        self.assertEqual(Image.objects.count(), 0)
        self.assertFalse(self.store.exists("assets/images/see-it/p/a.jpg"))

    def test_every_problem_is_reported_and_nothing_is_imported(self) -> None:
        path = pilot(self.folder, licence="made-up", kind="hologram")
        (self.folder / "images" / "b.jpg").unlink()
        data = json.loads(path.read_text(encoding="utf-8"))
        data["uses"][0]["book"] = "Narnia"
        data["uses"][1]["verse_end"] = 1
        data["uses"].append({**data["uses"][1], "image": "nope"})
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ImportProblems) as caught:
            import_pilot(path, self.store)
        text = "\n".join(caught.exception.problems)
        for expected in (
            "unknown licence 'made-up'",
            "unknown kind 'hologram'",
            "file images/b.jpg not found",
            "no book 'Narnia'",
            "bad verse range",
            "no such image",
        ):
            self.assertIn(expected, text)
        self.assertEqual(Image.objects.count(), 0)

    def test_a_key_outside_assets_images_is_refused(self) -> None:
        with self.assertRaises(ImportProblems):
            import_pilot(pilot(self.folder, cdn_key="elsewhere/a.jpg"), self.store)

    def test_the_command_imports_with_a_storage_folder(self) -> None:
        path = pilot(self.folder)
        root = Path(self.tmp.name) / "cmd-cdn"
        out = StringIO()
        call_command(
            "import_see_it", str(path), "--storage-root", str(root), stdout=out
        )
        self.assertEqual(Image.objects.count(), 2)
        self.assertTrue((root / "assets/images/see-it/p/a.jpg").is_file())
        self.assertIn("pictures: 2 new", out.getvalue())
        self.assertIn("/admin/tssite/image/review/", out.getvalue())

    def test_the_command_dry_run_writes_nothing(self) -> None:
        path = pilot(self.folder)
        root = Path(self.tmp.name) / "dry-cdn"
        out = StringIO()
        call_command(
            "import_see_it",
            str(path),
            "--storage-root",
            str(root),
            "--dry-run",
            stdout=out,
        )
        self.assertIn("Dry run, nothing written", out.getvalue())
        self.assertEqual(Image.objects.count(), 0)
        self.assertFalse(root.exists())

    def test_the_command_lists_problems_and_fails(self) -> None:
        path = pilot(self.folder, licence="made-up")
        err = StringIO()
        with self.assertRaises(CommandError):
            call_command("import_see_it", str(path), stderr=err, stdout=StringIO())
        self.assertIn("unknown licence", err.getvalue())
        with self.assertRaises(CommandError):
            call_command("import_see_it", "/no/such/file.json", stdout=StringIO())
