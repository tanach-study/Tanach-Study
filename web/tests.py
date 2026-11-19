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

    def test_old_home_address_redirects(self):
        response = self.client.get("/home/")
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

    def test_robots_and_sitemap(self):
        robots = self.client.get("/robots.txt")
        self.assertContains(robots, "Sitemap: http://testserver/sitemap.xml")
        sitemap = self.client.get("/sitemap.xml")
        self.assertContains(sitemap, "<loc>http://testserver/about/</loc>")
        self.assertContains(sitemap, "<loc>http://testserver/</loc>")

    @override_settings(NOINDEX_HOSTS=["testserver"])
    def test_robots_blocks_noindex_hosts(self):
        self.assertContains(self.client.get("/robots.txt"), "Disallow: /")


class StudyPageLinkTests(SimpleTestCase):
    def test_nav_and_footer_stay_on_this_site(self):
        response = self.client.get("/mishna-study/parts/")
        self.assertNotContains(response, "https://tanachstudy.com")
        self.assertContains(response, 'href="/about/"')
        self.assertContains(response, 'href="/contact/"')


@override_settings(
    CANONICAL_HOST="www.example.com",
    CANONICAL_REDIRECT_HOSTS=["old.example.com"],
    ALLOWED_HOSTS=["old.example.com", "www.example.com", "testserver"],
)
class CanonicalHostTests(SimpleTestCase):
    def test_other_hosts_redirect_with_path_and_query(self):
        response = self.client.get("/about/?x=1", HTTP_HOST="old.example.com")
        self.assertRedirects(
            response,
            "https://www.example.com/about/?x=1",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_canonical_host_is_served(self):
        self.assertEqual(
            self.client.get("/about/", HTTP_HOST="www.example.com").status_code, 200
        )

    @override_settings(CANONICAL_REDIRECT_HOSTS=[])
    def test_nothing_redirects_until_configured(self):
        self.assertEqual(
            self.client.get("/about/", HTTP_HOST="old.example.com").status_code, 200
        )
