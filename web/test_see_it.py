"""The See it panel, the staff preview and the image credits page."""

import re
from pathlib import Path

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from tssite.images.api import Image, ImageUse, ensure_reviewers_group
from tssite.library.api import Book
from tssite.testing import CDN_STORAGE, make_image, make_recording, make_use

PEREK = "/tanach-study/perakim/shofetim/6/"
PREVIEW = "/admin/see-it/shofetim/6/"
ON = {
    "SEE_IT_ENABLED": True,
    "LOCAL_CDN_ROOT": "",
    "CDN_BASE_URL": "https://cdn.example.com",
}


def staff(name: str = "staff") -> User:
    return User.objects.create_user(name, f"{name}@example.com", "pw", is_staff=True)


@override_settings(**CDN_STORAGE)
class SeeItTests(TestCase):
    def setUp(self) -> None:
        # Shofetim 6 has a class; Shofetim 7 is a text-only perek
        self.book: Book = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit.book
        self.shown = make_image("shown", title_en="Winepress")
        make_use(
            self.shown,
            self.book,
            6,
            11,
            caption_en="A rock-cut winepress",
            caption_he="יֶקֶב",
            why="Gideon threshes wheat in a winepress so the Midianites will not see it.",
        )
        self.pending = make_image(
            "waiting",
            review_status=Image.ReviewStatus.PENDING,
            title_en="Waiting picture",
            sensitive=True,
            rav_flag_type="idolatry",
            rav_flag_note="Rav to decide about this one",
        )
        make_use(self.pending, self.book, 6, 25, status=ImageUse.Status.SUGGESTED)

    # The public page

    @override_settings(**ON)
    def test_the_public_page_shows_approved_pictures_with_credit_and_alt(self) -> None:
        response = self.client.get(PEREK)
        self.assertContains(response, 'id="see-it"')
        self.assertContains(response, 'alt="A rock-cut winepress"')
        self.assertContains(response, 'loading="lazy"')
        self.assertContains(response, 'width="480" height="320"')
        self.assertContains(
            response, "https://cdn.example.com/assets/images/test/thumbs/shown.jpg"
        )
        self.assertContains(
            response, 'href="https://cdn.example.com/assets/images/test/shown.jpg"'
        )
        # Credit under the picture, always visible, with the licence link in the lightbox
        self.assertContains(response, "Tombah &middot; CC BY-SA 4.0")
        self.assertContains(
            response, 'href="https://creativecommons.org/licenses/by-sa/4.0/"'
        )
        self.assertContains(response, "Shofetim 6:11")
        self.assertContains(
            response, '<bdi lang="he" dir="rtl" class="see-it-caption-he">יֶקֶב</bdi>'
        )
        # In the Hebrew interface the caption's direction follows its own text
        self.assertContains(response, '<p class="see-it-caption" dir="auto">')
        self.assertContains(response, '<p class="see-it-pasuk" dir="auto">')
        self.assertContains(response, "see-it.js")
        self.assertContains(response, "see-it.css")
        self.assertContains(response, "<dialog")

    @override_settings(**ON)
    def test_the_public_page_hides_pending_pictures_and_review_details(self) -> None:
        response = self.client.get(PEREK)
        for hidden in (
            "Waiting picture",
            "waiting.jpg",
            "Rav to decide",
            "idolatry",
            "Pending",
            "Staff preview",
        ):
            self.assertNotContains(response, hidden)

    @override_settings(**ON)
    def test_a_sensitive_picture_shows_only_after_a_reviewer_cleared_it(self) -> None:
        make_use(self.pending, self.book, 6, 26, status=ImageUse.Status.CONFIRMED)
        # Marked approved and time-stamped, but with no reviewer on record
        # (say, an edit straight in the database): the page still hides it
        self.pending.review_status = Image.ReviewStatus.APPROVED
        self.pending.reviewed_at = timezone.now()
        self.pending.save()
        self.assertNotContains(self.client.get(PEREK), "waiting.jpg")
        rav = staff("rav")
        rav.groups.add(ensure_reviewers_group())
        self.pending.reviewed_by = rav
        self.pending.save()
        response = self.client.get(PEREK)
        self.assertContains(response, "waiting.jpg")
        # the public still never sees the flag or the note
        self.assertNotContains(response, "Rav to decide")
        self.assertNotContains(response, "idolatry")

    @override_settings(**ON)
    def test_a_perek_without_pictures_has_no_panel_and_loads_nothing_extra(
        self,
    ) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="9")
        response = self.client.get("/tanach-study/perakim/shofetim/9/")
        self.assertNotContains(response, "see-it")

    @override_settings(**ON)
    def test_a_text_only_perek_gets_the_panel_too(self) -> None:
        make_use(make_image("seven"), self.book, 7, 5)
        response = self.client.get("/tanach-study/perakim/shofetim/7/")
        self.assertContains(response, "The class on this perek is coming soon")
        self.assertContains(response, 'id="see-it"')

    @override_settings(SEE_IT_ENABLED=False)
    def test_nothing_shows_publicly_until_the_setting_is_on(self) -> None:
        response = self.client.get(PEREK)
        self.assertNotContains(response, "see-it")
        self.assertNotContains(response, "/credits/images/")

    # Caching: the public page is the same for everyone

    @override_settings(**ON)
    def test_the_public_page_is_cacheable_and_ignores_who_is_signed_in(self) -> None:
        anonymous = self.client.get(PEREK)
        self.assertIn("public", anonymous["Cache-Control"])
        self.assertIn("s-maxage", anonymous["Cache-Control"])
        self.client.force_login(staff())
        as_staff = self.client.get(PEREK)
        self.assertEqual(as_staff.content, anonymous.content)
        self.assertEqual(as_staff["Cache-Control"], anonymous["Cache-Control"])
        self.assertNotContains(as_staff, "Waiting picture")

    # The staff preview

    @override_settings(**ON)
    def test_the_preview_needs_a_staff_login(self) -> None:
        response = self.client.get(PREVIEW)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/admin/login/"))
        self.assertIn("next=", response["Location"])
        self.client.force_login(User.objects.create_user("visitor", password="pw"))
        self.assertEqual(self.client.get(PREVIEW).status_code, 302)

    @override_settings(**ON)
    def test_the_preview_shows_pending_pictures_and_flags_and_is_never_cached(
        self,
    ) -> None:
        self.client.force_login(staff())
        response = self.client.get(PREVIEW)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Staff preview.")
        self.assertContains(response, "Waiting picture")
        self.assertContains(response, "Rav flag: idolatry")
        self.assertContains(response, "Rav to decide about this one")
        self.assertContains(response, "including 1 not yet approved")
        self.assertContains(response, "/admin/tssite/image/review/")
        cache_control = response["Cache-Control"]
        self.assertIn("no-store", cache_control)
        self.assertNotIn("public", cache_control)

    @override_settings(**ON)
    def test_the_preview_can_be_flipped_to_the_public_view(self) -> None:
        self.client.force_login(staff())
        response = self.client.get(PREVIEW, {"public": "1"})
        self.assertContains(response, "This is what visitors see")
        self.assertContains(response, "Winepress")
        self.assertNotContains(response, "Waiting picture")
        self.assertNotContains(response, "Rav to decide")

    @override_settings(SEE_IT_ENABLED=False)
    def test_the_preview_works_while_the_public_panel_is_off(self) -> None:
        self.client.force_login(staff())
        self.assertContains(self.client.get(PREVIEW), "Waiting picture")
        self.assertNotContains(self.client.get(PEREK), "see-it")

    @override_settings(**ON)
    def test_the_preview_of_a_perek_with_no_pictures_says_so(self) -> None:
        self.client.force_login(staff())
        response = self.client.get("/admin/see-it/shofetim/12/")
        self.assertContains(response, "No pictures are attached to this perek yet.")

    @override_settings(**ON)
    def test_a_rejected_picture_is_not_even_in_the_preview(self) -> None:
        self.pending.review_status = Image.ReviewStatus.REJECTED
        self.pending.save()
        self.client.force_login(staff())
        self.assertNotContains(self.client.get(PREVIEW), "Waiting picture")

    # The credits page

    @override_settings(**ON)
    def test_the_credits_page_lists_each_public_picture_with_its_licence(self) -> None:
        response = self.client.get("/credits/images/")
        self.assertContains(response, "Image credits")
        self.assertContains(response, "Winepress")
        self.assertContains(response, "Tombah")
        self.assertContains(
            response, 'href="https://creativecommons.org/licenses/by-sa/4.0/"'
        )
        self.assertContains(
            response, 'href="https://commons.wikimedia.org/wiki/File:Winepress.jpg"'
        )
        self.assertContains(response, 'href="/tanach-study/perakim/shofetim/6/#see-it"')
        self.assertContains(response, "1 picture.")
        self.assertNotContains(response, "Waiting picture")
        self.assertIn("public", response["Cache-Control"])

    @override_settings(**ON)
    def test_the_credits_page_says_when_a_picture_was_adapted(self) -> None:
        Image.objects.filter(pk=self.shown.pk).update(
            adaptation_note="Cropped from stereograph"
        )
        self.assertContains(
            self.client.get("/credits/images/"), "(Cropped from stereograph)"
        )

    @override_settings(**ON)
    def test_credits_never_link_to_an_unsafe_address(self) -> None:
        Image.objects.filter(pk=self.shown.pk).update(source_url="javascript:alert(1)")
        response = self.client.get("/credits/images/")
        self.assertNotContains(response, "javascript:")

    @override_settings(SEE_IT_ENABLED=False)
    def test_the_credits_page_is_a_404_while_the_panel_is_off(self) -> None:
        self.assertEqual(self.client.get("/credits/images/").status_code, 404)

    @override_settings(**ON)
    def test_the_footers_link_to_the_credits(self) -> None:
        for path in (PEREK, "/schedules/"):
            self.assertContains(self.client.get(path), 'href="/credits/images/"')

    @override_settings(**ON)
    def test_the_perek_page_contains_no_inline_script(self) -> None:
        html = self.client.get(PEREK).content.decode()
        see_it = html[html.index('id="see-it"') :]
        self.assertIsNone(re.search(r"<script(?![^>]*\ssrc=)", see_it))
        self.assertNotIn("onclick=", see_it)


class SeeItStylesheetTests(SimpleTestCase):
    def test_the_lightbox_buttons_stay_left_to_right_in_hebrew(self) -> None:
        # found in the visual QA pass of the integration build: in /he/ "Next →" sat on
        # the left and "1 of 4" read "of 4 1"; ArrowLeft goes to the previous picture
        css = (Path(__file__).parent / "static/web/css/see-it.css").read_text()
        nav = css[css.index(".see-it-nav {") :].split("}")[0]
        self.assertIn("direction: ltr", nav)
