import runpy
from pathlib import Path

import gunicorn
from django.conf import settings
from django.test import SimpleTestCase, override_settings

from web.views.common import load_data


class MarketingPagesTests(SimpleTestCase):
    def test_every_marketing_page_renders(self):
        for key, page in load_data("marketing/pages.json").items():
            with self.subTest(path=page["path"]):
                response = self.client.get(page["path"])
                self.assertEqual(response.status_code, 200, key)
                self.assertContains(response, "<title>")
                self.assertNotContains(response, "squarespace.com")

    def test_embedded_videos_get_a_referrer(self):
        # With "same-origin" YouTube refuses to play embeds (error 153)
        response = self.client.get("/about/")
        self.assertEqual(response["Referrer-Policy"], "strict-origin-when-cross-origin")

    def test_slashless_url_redirects(self):
        response = self.client.get("/about")
        self.assertRedirects(response, "/about/", status_code=301)

    def test_nav_marks_the_current_page(self):
        response = self.client.get("/about/")
        self.assertContains(response, 'href="/about/" aria-current="page"')

    def test_home_page_is_served_at_the_root(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>Tanach Study</title>")
        self.assertContains(response, "svg-elem-10")

    def test_social_icons_are_inside_the_nav_for_the_mobile_menu(self):
        html = self.client.get("/about/").content.decode()
        nav = html.split('<nav id="site-nav">')[1].split("</nav>")[0]
        self.assertIn('class="social"', nav)

    def test_contact_form_button_is_centered(self):
        self.assertContains(self.client.get("/contact/"), 'class="form centered"')

    def test_old_home_address_redirects_in_one_hop(self):
        for path in ("/home", "/home/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertRedirects(
                    response, "/", status_code=301, fetch_redirect_response=False
                )

    def test_program_landing_pages_sit_at_the_prefix_roots(self):
        for path in (
            "/tanach-study/",
            "/parasha-study/",
            "/parasha-plus-study/",
            "/mishna-study/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_mishna_landing_replaced_the_parts_list_at_its_root(self):
        # The Sedarim grid that used to be here lives at /mishna-study/parts/
        response = self.client.get("/mishna-study/")
        self.assertNotContains(response, "msred")
        self.assertContains(response, 'href="/mishna-study/parts/"')
        self.assertContains(self.client.get("/mishna-study/parts/"), "Sedarim")

    def test_collections_list_their_pages_and_link_neighbours(self):
        listing = self.client.get("/emunah-study/")
        self.assertContains(listing, 'href="/emunah-study/episode-8/"')
        episode = self.client.get("/emunah-study/episode-8/")
        self.assertContains(episode, 'href="/emunah-study/episode-7/"')
        self.assertContains(episode, 'href="/emunah-study/episode-9/"')
        self.assertContains(episode, "youtube.com/embed/")

    @override_settings(ALLOWED_HOSTS=["testserver", "lachish.tanachstudy.com"])
    def test_robots_is_the_same_on_every_host(self):
        for host in ("testserver", "lachish.tanachstudy.com"):
            with self.subTest(host=host):
                robots = self.client.get("/robots.txt", HTTP_HOST=host).content
                self.assertEqual(robots.decode(), "User-agent: *\nDisallow:\n")

    def test_there_is_no_sitemap(self):
        self.assertEqual(self.client.get("/sitemap.xml").status_code, 404)


class StudyPageLinkTests(SimpleTestCase):
    def test_nav_and_footer_stay_on_this_site(self):
        response = self.client.get("/mishna-study/parts/")
        self.assertNotContains(response, "https://tanachstudy.com")
        self.assertContains(response, 'href="/about/"')
        self.assertContains(response, 'href="/contact/"')


class SecurityHeadersTests(SimpleTestCase):
    def test_pages_send_a_content_security_policy(self):
        response = self.client.get("/about/")
        enforced = response["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", enforced)
        self.assertIn("object-src 'none'", enforced)
        self.assertIn(
            "default-src 'self'", response["Content-Security-Policy-Report-Only"]
        )

    def test_every_host_the_pages_embed_is_in_the_full_policy(self):
        # The report-only policy has to name each third party the pages load
        policy = settings.CONTENT_SECURITY_POLICY_REPORT_ONLY
        for host in (
            "https://donorbox.org",
            "https://www.youtube.com",
            "https://fonts.googleapis.com",
            "https://fonts.gstatic.com",
            "https://cdn.tanachstudy.com",
        ):
            with self.subTest(host=host):
                self.assertIn(host, policy)

    def test_non_html_responses_get_no_content_security_policy(self):
        response = self.client.get("/robots.txt")
        self.assertNotIn("Content-Security-Policy", response)

    def test_cookies_are_secure_outside_development(self):
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        cookie = self.client.get("/admin/login/").cookies["csrftoken"]
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])

    def test_gunicorn_does_not_announce_itself(self):
        original = gunicorn.SERVER
        self.addCleanup(setattr, gunicorn, "SERVER", original)
        runpy.run_path(str(Path(settings.BASE_DIR) / "gunicorn.conf.py"))
        self.assertNotIn("gunicorn", gunicorn.SERVER.lower())
