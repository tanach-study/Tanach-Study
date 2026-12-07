"""The picture admin: the review queue, the actions, and what editing may change."""

from django.contrib.auth.models import User
from django.http.response import HttpResponseBase
from django.test import TestCase
from django.urls import reverse

from tssite.images.api import Image, ImageUse, ensure_reviewers_group, public_images
from tssite.library.api import Book
from tssite.testing import make_image, make_recording, make_use

PASSWORD = "pw-for-tests"


def make_user(name: str, *, superuser: bool = True, reviewer: bool = False) -> User:
    user = User.objects.create_user(name, f"{name}@example.com", PASSWORD)
    user.is_staff = True
    user.is_superuser = superuser
    user.save()
    if reviewer:
        user.groups.add(ensure_reviewers_group())
    return user


def form_data(image: Image, **changes: str) -> dict[str, str]:
    """What the admin change form posts for `image` (the review fields are read-only)."""
    data = {
        "ref": image.ref or "",
        "kind": image.kind,
        "title_en": image.title_en,
        "title_he": image.title_he,
        "description": image.description,
        "cdn_key": image.cdn_key,
        "width": str(image.width),
        "height": str(image.height),
        "thumb_cdn_key": image.thumb_cdn_key,
        "thumb_width": str(image.thumb_width),
        "thumb_height": str(image.thumb_height),
        "author": image.author,
        "licence": image.licence,
        "licence_name": image.licence_name,
        "licence_url": image.licence_url,
        "source_name": image.source_name,
        "source_url": image.source_url,
        "attribution": image.attribution,
        "adaptation_note": image.adaptation_note,
        "file_url": image.file_url,
        "rights_note": image.rights_note,
        "rav_flag_type": image.rav_flag_type,
        "rav_flag_note": image.rav_flag_note,
        "review_note": image.review_note,
        "uses-TOTAL_FORMS": "0",
        "uses-INITIAL_FORMS": "0",
        "uses-MIN_NUM_FORMS": "0",
        "uses-MAX_NUM_FORMS": "1000",
    }
    if image.sensitive:
        data["sensitive"] = "on"
    data.update(changes)
    return data


class AdminTests(TestCase):
    def setUp(self) -> None:
        self.book: Book = make_recording(
            section="shofetim", section_title="Shofetim", unit="2"
        ).part.unit.book
        self.admin = make_user("admin")
        self.rav = make_user("rav", reviewer=True)
        self.plain = make_image(
            "plain",
            review_status=Image.ReviewStatus.PENDING,
            title_en="Plain winepress",
        )
        make_use(
            self.plain,
            self.book,
            6,
            11,
            status=ImageUse.Status.SUGGESTED,
            why="Gideon hides",
        )
        self.flagged = make_image(
            "flagged",
            review_status=Image.ReviewStatus.PENDING,
            sensitive=True,
            title_en="Baal figurine",
            rav_flag_type="idolatry",
            rav_flag_note="Rav to approve whether it may be shown",
        )
        make_use(self.flagged, self.book, 2, 13, status=ImageUse.Status.SUGGESTED)
        self.queue = reverse("admin:tssite_image_review")

    def login(self, user: User) -> None:
        self.client.force_login(user)

    def decide(
        self, image: Image, decision: str, *, follow: bool = False, **extra: str
    ) -> HttpResponseBase:
        url = reverse("admin:tssite_image_decide", args=[image.pk, decision])
        return self.client.post(url, extra, follow=follow)

    # Who can get in

    def test_the_queue_needs_a_staff_login(self) -> None:
        response = self.client.get(self.queue)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])
        visitor = User.objects.create_user("visitor", password=PASSWORD)
        self.client.force_login(visitor)
        self.assertEqual(self.client.get(self.queue).status_code, 302)

    def test_staff_without_the_picture_permission_get_403(self) -> None:
        self.login(make_user("limited", superuser=False))
        self.assertEqual(self.client.get(self.queue).status_code, 403)
        self.assertEqual(self.decide(self.plain, "approve").status_code, 403)
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "pending")

    # The queue

    def test_the_queue_shows_the_rav_flags_credits_and_pasukim(self) -> None:
        self.login(self.admin)
        response = self.client.get(self.queue)
        self.assertContains(response, "Baal figurine")
        self.assertContains(response, "Rav flag: idolatry")
        self.assertContains(response, "Rav to approve whether it may be shown")
        self.assertContains(response, "Plain winepress")
        self.assertContains(response, "Tombah")
        self.assertContains(response, "CC BY-SA 4.0")
        self.assertContains(response, "Shofetim 2:13")
        self.assertContains(response, "Gideon hides")
        self.assertContains(response, "Flagged for a rav (1)")

    def test_on_a_phone_a_wide_picture_cannot_stretch_the_card(self) -> None:
        # found in the visual QA pass: a one-column grid track is minmax(auto, 1fr),
        # so a picture with a wide width attribute made the page scroll sideways
        self.login(self.admin)
        html = self.client.get(self.queue).content.decode()
        self.assertIn("grid-template-columns: minmax(0, 1fr)", html)

    def test_a_long_credit_url_wraps_instead_of_widening_the_phone_page(self) -> None:
        # found in the visual QA pass: imported credits can hold bare 100-character
        # URLs, which made the queue scroll sideways (652 px on a 390 px phone)
        self.login(self.admin)
        html = self.client.get(self.queue).content.decode()
        self.assertIn(".rq-card { overflow-wrap: anywhere; }", html)

    def test_the_flagged_tab_lists_only_flagged_pictures(self) -> None:
        self.login(self.admin)
        response = self.client.get(self.queue, {"show": "flagged"})
        self.assertContains(response, "Baal figurine")
        self.assertNotContains(response, "Plain winepress")
        response = self.client.get(self.queue, {"show": "ordinary"})
        self.assertContains(response, "Plain winepress")
        self.assertNotContains(response, "Baal figurine")

    def test_a_non_reviewer_sees_the_approve_button_disabled_on_a_flagged_picture(
        self,
    ) -> None:
        self.login(self.admin)
        response = self.client.get(self.queue, {"show": "flagged"})
        self.assertContains(response, "Needs an Image reviewer")
        self.login(self.rav)
        response = self.client.get(self.queue, {"show": "flagged"})
        self.assertNotContains(response, "Needs an Image reviewer")

    def test_the_list_links_to_the_queue(self) -> None:
        self.login(self.admin)
        response = self.client.get(reverse("admin:tssite_image_changelist"))
        self.assertContains(response, self.queue)
        self.assertContains(response, "Rav: idolatry")

    def test_the_spec_filter_url_works(self) -> None:
        self.login(self.admin)
        response = self.client.get(
            reverse("admin:tssite_image_changelist"),
            {"review_status": "pending", "sensitive": "1"},
        )
        self.assertContains(response, "Baal figurine")
        self.assertNotContains(response, "Plain winepress")

    # Approve and reject

    def test_staff_approve_an_ordinary_picture_from_the_queue(self) -> None:
        self.login(self.admin)
        response = self.decide(self.plain, "approve", note="ok")
        self.assertRedirects(response, self.queue, fetch_redirect_response=False)
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "approved")
        self.assertEqual(self.plain.reviewed_by, self.admin)
        self.assertEqual(self.plain.uses.get().status, "confirmed")
        self.assertTrue(public_images().filter(pk=self.plain.pk).exists())

    def test_a_non_reviewer_cannot_approve_a_sensitive_picture_even_a_superuser(
        self,
    ) -> None:
        self.login(self.admin)
        response = self.decide(self.flagged, "approve", follow=True)
        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.review_status, "pending")
        self.assertContains(response, "Image reviewers")
        self.assertFalse(public_images().exists())

    def test_a_reviewer_approves_a_sensitive_picture(self) -> None:
        self.login(self.rav)
        self.decide(self.flagged, "approve")
        self.flagged.refresh_from_db()
        self.assertEqual(self.flagged.review_status, "approved")
        self.assertEqual(self.flagged.reviewed_by, self.rav)
        self.assertTrue(public_images().filter(pk=self.flagged.pk).exists())

    def test_reject_and_send_back(self) -> None:
        self.login(self.admin)
        self.decide(self.plain, "reject")
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "rejected")
        self.decide(self.plain, "pending")
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "pending")

    def test_decisions_only_by_post_and_unknown_ones_do_nothing(self) -> None:
        self.login(self.admin)
        url = reverse("admin:tssite_image_decide", args=[self.plain.pk, "approve"])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.decide(self.plain, "bless", follow=True)
        self.assertContains(response, "Unknown decision")
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "pending")

    def test_the_next_address_cannot_send_staff_off_the_site(self) -> None:
        self.login(self.admin)
        response = self.decide(self.plain, "approve", next="https://evil.example/")
        self.assertRedirects(response, self.queue, fetch_redirect_response=False)

    def test_the_list_actions_approve_what_they_may_and_report_the_rest(self) -> None:
        self.login(self.admin)
        response = self.client.post(
            reverse("admin:tssite_image_changelist"),
            {
                "action": "approve_selected",
                "_selected_action": [str(self.plain.pk), str(self.flagged.pk)],
            },
            follow=True,
        )
        self.plain.refresh_from_db()
        self.flagged.refresh_from_db()
        self.assertEqual(self.plain.review_status, "approved")
        self.assertEqual(self.flagged.review_status, "pending")
        self.assertContains(response, "1 picture(s) approved.")
        self.assertContains(response, "Image reviewers")

    # The form cannot approve

    def test_the_change_form_cannot_approve_a_picture(self) -> None:
        self.login(self.admin)
        url = reverse("admin:tssite_image_change", args=[self.plain.pk])
        data = form_data(self.plain, title_en="Retitled")
        data["review_status"] = "approved"
        self.client.post(url, data)
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.title_en, "Retitled")
        self.assertEqual(self.plain.review_status, "pending")

    def test_only_a_reviewer_can_clear_the_sensitive_flag(self) -> None:
        url = reverse("admin:tssite_image_change", args=[self.flagged.pk])
        self.login(self.admin)
        data = form_data(self.flagged)
        data.pop("sensitive")
        self.client.post(url, data)
        self.flagged.refresh_from_db()
        self.assertTrue(self.flagged.sensitive)
        self.login(self.rav)
        self.client.post(url, data)
        self.flagged.refresh_from_db()
        self.assertFalse(self.flagged.sensitive)

    def test_editing_the_credit_of_an_approved_picture_sends_it_back_to_the_queue(
        self,
    ) -> None:
        self.login(self.admin)
        self.decide(self.plain, "approve")
        url = reverse("admin:tssite_image_change", args=[self.plain.pk])
        self.client.post(url, form_data(self.plain, title_en="Better title"))
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.review_status, "approved")
        self.client.post(url, form_data(self.plain, author="Someone else"))
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.author, "Someone else")
        self.assertEqual(self.plain.review_status, "pending")
        self.assertEqual(self.plain.uses.get().status, "suggested")

    def test_a_new_ai_image_is_sensitive_whatever_the_form_says(self) -> None:
        self.login(self.admin)
        data = form_data(
            self.plain,
            ref="ai-1",
            cdn_key="assets/images/ai.jpg",
            kind="ai",
            licence="purchased",
        )
        self.client.post(reverse("admin:tssite_image_add"), data)
        image = Image.objects.get(ref="ai-1")
        self.assertTrue(image.sensitive)
        self.assertEqual(image.review_status, "pending")
