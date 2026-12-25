import datetime
import runpy
import uuid
from pathlib import Path

import gunicorn
from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.models import Schedule, SchedulePause, Sponsor
from tssite.testing import make_recording
from web.schemas import (
    marketing_pages,
    parts_file,
    yerushalmi,
)


class DataFileTests(SimpleTestCase):
    """Every JSON file under web/data/ parses into its schema."""

    def test_part_lists_and_yerushalmi_parse(self) -> None:
        self.assertTrue(parts_file("mishna_parts"))
        self.assertTrue(parts_file("talmud_parts"))
        self.assertTrue(yerushalmi().torah)


class MarketingPagesTests(TestCase):
    def test_every_marketing_page_renders(self) -> None:
        for key, page in marketing_pages().items():
            with self.subTest(path=page.path):
                response = self.client.get(page.path)
                self.assertEqual(response.status_code, 200, key)
                self.assertContains(response, "<title>")
                self.assertNotContains(response, "squarespace.com")

    def test_embedded_videos_get_a_referrer(self) -> None:
        # With "same-origin" YouTube refuses to play embeds (error 153)
        response = self.client.get("/about/")
        self.assertEqual(response["Referrer-Policy"], "strict-origin-when-cross-origin")

    def test_slashless_url_redirects(self) -> None:
        response = self.client.get("/about")
        self.assertRedirects(response, "/about/", status_code=301)

    def test_menu_marks_the_current_page(self) -> None:
        response = self.client.get("/tanach-study/")
        self.assertContains(response, 'href="/tanach-study/" aria-current="page"')

    def test_home_page_is_served_at_the_root(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>Tanach Study</title>")
        self.assertContains(
            response, "tanach-study_horizontal-hebrew_color-on-light.svg"
        )

    def test_social_icons_are_in_the_footer(self) -> None:
        html = self.client.get("/about/").content.decode()
        footer = html.split('<footer class="site-footer">')[1].split("</footer>")[0]
        self.assertIn('class="social"', footer)

    def test_contact_form_button_is_centered(self) -> None:
        self.assertContains(self.client.get("/contact/"), 'class="form centered"')

    def test_old_home_address_redirects_in_one_hop(self) -> None:
        for path in ("/home", "/home/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertRedirects(
                    response, "/", status_code=301, fetch_redirect_response=False
                )

    def test_program_landing_pages_sit_at_the_prefix_roots(self) -> None:
        for path in (
            "/tanach-study/",
            "/parasha-study/",
            "/parasha-plus-study/",
            "/mishna-study/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_mishna_landing_replaced_the_parts_list_at_its_root(self) -> None:
        # The Sedarim grid that used to be here lives at /mishna-study/parts/
        response = self.client.get("/mishna-study/")
        self.assertNotContains(response, "msred")
        self.assertContains(response, 'href="/mishna-study/parts/"')
        self.assertContains(self.client.get("/mishna-study/parts/"), "Sedarim")

    def test_collections_list_their_pages_and_link_neighbours(self) -> None:
        listing = self.client.get("/emunah-study/")
        self.assertContains(listing, 'href="/emunah-study/episode-8/"')
        episode = self.client.get("/emunah-study/episode-8/")
        self.assertContains(episode, 'href="/emunah-study/episode-7/"')
        self.assertContains(episode, 'href="/emunah-study/episode-9/"')
        self.assertContains(episode, "youtube.com/embed/")

    @override_settings(ALLOWED_HOSTS=["testserver", "www.tanachstudy.com"])
    def test_robots_is_the_same_on_every_host(self) -> None:
        for host in ("testserver", "www.tanachstudy.com"):
            with self.subTest(host=host):
                robots = self.client.get("/robots.txt", HTTP_HOST=host).content
                self.assertEqual(robots.decode(), "User-agent: *\nDisallow:\n")

    def test_there_is_no_sitemap(self) -> None:
        self.assertEqual(self.client.get("/sitemap.xml").status_code, 404)


class StudyPageLinkTests(SimpleTestCase):
    def test_nav_and_footer_stay_on_this_site(self) -> None:
        response = self.client.get("/mishna-study/parts/")
        self.assertNotContains(response, "https://tanachstudy.com")
        self.assertContains(response, 'href="/about/"')
        self.assertContains(response, 'href="/contact/"')


class SecurityHeadersTests(SimpleTestCase):
    def test_pages_send_a_content_security_policy(self) -> None:
        response = self.client.get("/about/")
        enforced = response["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", enforced)
        self.assertIn("object-src 'none'", enforced)
        self.assertIn(
            "default-src 'self'", response["Content-Security-Policy-Report-Only"]
        )

    def test_every_host_the_pages_embed_is_in_the_full_policy(self) -> None:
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

    def test_non_html_responses_get_no_content_security_policy(self) -> None:
        response = self.client.get("/robots.txt")
        self.assertNotIn("Content-Security-Policy", response)

    def test_cookies_are_secure_outside_development(self) -> None:
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        cookie = self.client.get("/admin/login/").cookies["csrftoken"]
        self.assertTrue(cookie["secure"])
        self.assertTrue(cookie["httponly"])

    def test_gunicorn_does_not_announce_itself(self) -> None:
        original = gunicorn.SERVER
        self.addCleanup(setattr, gunicorn, "SERVER", original)
        runpy.run_path(str(Path(settings.BASE_DIR) / "gunicorn.conf.py"))
        self.assertNotIn("gunicorn", gunicorn.SERVER.lower())


class ScheduleTests(TestCase):
    """The schedule pages, with a few classes in a throwaway database."""

    def setUp(self) -> None:
        for n in range(1, 6):
            make_recording(unit=str(n))
        self.today = datetime.date.today()
        self.schedule = Schedule.objects.create(
            name="Test schedule", start_date=self.today - datetime.timedelta(days=2)
        )

    def test_list_links_to_each_schedule(self) -> None:
        response = self.client.get("/schedules/")
        self.assertContains(response, "Test schedule")
        self.assertContains(response, f'href="/schedules/{self.schedule.id}/"')

    def test_detail_shows_the_calendar_list_pauses_and_forms(self) -> None:
        SchedulePause.objects.create(
            schedule=self.schedule,
            start_date=self.today + datetime.timedelta(days=10),
            end_date=self.today + datetime.timedelta(days=12),
        )
        response = self.client.get(f"/schedules/{self.schedule.id}/")
        self.assertContains(response, 'data-view="calendar"')
        self.assertContains(response, 'data-view="list"')
        self.assertContains(response, "Upcoming")
        # the dates are shown as they are stored
        first, end = (self.today + datetime.timedelta(days=n) for n in (10, 12))
        self.assertContains(
            response, f"{first:%a %b} {first.day} – {end:%a %b} {end.day}"
        )
        self.assertContains(response, 'data-open="new-pause"')
        self.assertContains(response, 'data-open="new-schedule"')

    def test_the_forms_cannot_be_saved_yet(self) -> None:
        html = self.client.get(f"/schedules/{self.schedule.id}/").content.decode()
        self.assertEqual(html.count("<form"), 2)
        self.assertEqual(html.count('method="dialog"'), 2)
        self.assertEqual(html.count("disabled>"), 2)

    def test_unknown_schedule_is_a_404(self) -> None:
        response = self.client.get(f"/schedules/{uuid.uuid4()}/")
        self.assertEqual(response.status_code, 404)

    def test_old_addresses_redirect(self) -> None:
        old = self.client.get(f"/schedule/{self.schedule.id}")
        self.assertRedirects(
            old,
            f"/schedules/{self.schedule.id}/",
            status_code=301,
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get("/schedules"),
            "/schedules/",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_first_class_is_on_the_start_date(self) -> None:
        monday = datetime.date(2026, 11, 23)
        started = Schedule.objects.create(name="Monday", start_date=monday)
        items = started.get_classes(until=monday)
        self.assertEqual([d for d, _ in items], [monday])

    def test_daily_tanach_shows_two_perakim_a_day(self) -> None:
        daily = Schedule.objects.create(
            name="Daily Tanach", start_date=self.today, pace=2
        )
        response = self.client.get(f"/schedules/{daily.id}/")
        self.assertContains(response, "2 classes a day")
        # the first learning days (in the list of what is coming)
        self.assertContains(response, "Yehoshua 1, 2")
        self.assertContains(response, "Yehoshua 3, 4")
        self.assertContains(self.client.get("/schedules/"), "2 classes a day")
        feed = self.client.get(f"/feeds/rss/schedule/{daily.id}")
        self.assertEqual(feed.status_code, 200)

    def test_a_schedule_that_has_not_started_has_no_classes(self) -> None:
        later = Schedule.objects.create(
            name="Later", start_date=self.today + datetime.timedelta(days=3)
        )
        self.assertEqual(later.get_classes(), [])
        response = self.client.get(f"/schedules/{later.id}/")
        self.assertContains(response, "Starts ")


class ParashaSponsorTests(TestCase):
    """A book's sponsor can hold the two-character sequence backslash-n for a line
    break; the sefer page and the parasha page both show it as two lines."""

    def make(self, sponsor: str) -> None:
        recording = make_recording(
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="noah",
            unit_title="Noach",
            part="1",
        )
        book = recording.part.unit.book
        book.sponsor = Sponsor.objects.create(text=sponsor)
        book.save()

    def test_a_two_line_sponsor_is_two_lines_on_the_parasha_page(self) -> None:
        self.make("In Memory of A\\nAbraham B")
        response = self.client.get("/parasha-study/perakim/bereshit/noah/")
        self.assertContains(
            response, '<h4 class="center">In Memory of A<br>Abraham B</h4>'
        )
        self.assertNotContains(response, "\\n")

    def test_a_one_line_sponsor_is_unchanged(self) -> None:
        self.make("In Memory of A")
        response = self.client.get("/parasha-study/perakim/bereshit/noah/")
        self.assertContains(response, '<h4 class="center">In Memory of A</h4>')


class LibraryTests(TestCase):
    def setUp(self) -> None:
        from tssite.models import Teacher

        self.rav = Teacher.objects.create(
            title="Rabbi", fname="Dan", lname="Levy", short_bio="", long_bio=""
        )
        self.dr = Teacher.objects.create(
            title="Dr.", fname="Ann", lname="Cohen", short_bio="", long_bio=""
        )
        make_recording(section="yehoshua", unit="1", teacher=self.rav, audio="a.mp3")
        make_recording(section="shoftim", unit="2", teacher=self.dr)
        make_recording(
            division="mishna",
            segment="zeraim",
            section="berachot",
            unit="1",
            part="2",
            teacher=self.dr,
        )

    def test_lists_everything(self) -> None:
        response = self.client.get("/library/")
        self.assertContains(response, "3 recordings")
        self.assertContains(response, "/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "https://cdn.tanachstudy.com/a.mp3")

    def test_filters_by_program_teacher_and_sefer(self) -> None:
        self.assertContains(self.client.get("/library/?program=mishna"), "1 recording<")
        self.assertContains(
            self.client.get("/library/?teacher=dr-ann-cohen"), "2 recordings"
        )
        response = self.client.get("/library/?program=tanach&sefer=shoftim")
        self.assertContains(response, "1 recording<")
        self.assertNotContains(response, "perakim/yehoshua")

    def test_empty_result_and_bad_page(self) -> None:
        self.assertContains(
            self.client.get("/library/?sefer=nope"), "No recordings match"
        )
        self.assertEqual(self.client.get("/library/?page=abc").status_code, 200)


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class NoRecordingNoticeTests(TestCase):
    """A perek whose recording or te'amim reading has no file says so, in place of
    a player with nothing to play."""

    def test_perek_without_audio_shows_a_notice_and_no_player(self) -> None:
        make_recording(unit="1", audio=None)
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "No recording yet.")
        # the dock's own <audio data-dock-audio> is on every page; a card player
        # carries data-title
        self.assertNotContains(response, "<audio src=")
        self.assertNotContains(response, "speed-selector")

    def test_perek_with_audio_keeps_its_player(self) -> None:
        make_recording(unit="2", audio="archives/Nach/yehoshua-2.mp3")
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, "<audio src=")
        self.assertNotContains(response, "No recording yet.")

    def test_a_missing_perek_is_still_a_404_not_a_neighbour(self) -> None:
        make_recording(unit="1", audio=None)
        response = self.client.get("/tanach-study/perakim/yehoshua/9/")
        self.assertEqual(response.status_code, 404)


class NoAutoplayTests(SimpleTestCase):
    """Nothing on the site plays sound until the learner presses play."""

    def test_templates_never_autoplay(self) -> None:
        root = Path(__file__).parent / "templates"
        for path in root.rglob("*.html"):
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotIn("autoplay", text, f"{path} mentions autoplay")

    def test_players_do_not_preload_audio(self) -> None:
        root = Path(__file__).parent / "templates" / "web"
        for name in ("audio_player.html", "combo_player.html", "teamim_card.html"):
            text = (root / "partials" / name).read_text(encoding="utf-8")
            self.assertIn('preload="none"', text, name)


class PerekNavigationTests(TestCase):
    """Breadcrumbs and Previous/Next on a Tanach perek page."""

    def setUp(self) -> None:
        for sefer, title in (("yehoshua", "Yehoshua"), ("shofetim", "Shofetim")):
            for n in (1, 2, 3):
                make_recording(section=sefer, section_title=title, unit=str(n))

    def get(self, sefer: str, perek: str) -> str:
        response = self.client.get(f"/tanach-study/perakim/{sefer}/{perek}/")
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_breadcrumbs_lead_back_up(self) -> None:
        html = self.get("yehoshua", "2")
        self.assertIn('aria-label="Breadcrumb"', html)
        self.assertIn('<a href="/tanach-study/">Tanach Study</a>', html)
        self.assertIn('<a href="/tanach-study/sefarim/yehoshua/">Yehoshua</a>', html)
        self.assertIn('aria-current="page">Perek 2</span>', html)

    def test_previous_and_next_name_the_perek(self) -> None:
        html = self.get("yehoshua", "2")
        self.assertIn('href="/tanach-study/perakim/yehoshua/1/"', html)
        self.assertIn('<span class="perek-step-name">Perek 1</span>', html)
        self.assertIn('href="/tanach-study/perakim/yehoshua/3/"', html)
        self.assertIn('<span class="perek-step-name">Perek 3</span>', html)

    def test_next_crosses_into_the_next_sefer(self) -> None:
        html = self.get("yehoshua", "3")
        self.assertIn('href="/tanach-study/perakim/shofetim/1/"', html)
        self.assertIn('<span class="perek-step-name">Shofetim 1</span>', html)

    def test_previous_crosses_into_the_previous_sefer(self) -> None:
        html = self.get("shofetim", "1")
        self.assertIn('href="/tanach-study/perakim/yehoshua/3/"', html)
        self.assertIn('<span class="perek-step-name">Yehoshua 3</span>', html)

    def test_no_link_past_the_ends_of_nach(self) -> None:
        self.assertNotIn('rel="prev"', self.get("yehoshua", "1"))
        self.assertNotIn('rel="next"', self.get("shofetim", "3"))


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class PlayerCardHeadingTests(TestCase):
    """A card shows its perek, daf or part as a plain heading; it does not claim
    that anything is playing (the dock does that once something is)."""

    def setUp(self) -> None:
        self.pages: dict[str, str] = {}
        make_recording(audio="a.mp3", unit="3")
        self.pages["tanach"] = "/tanach-study/perakim/yehoshua/3/"
        part = make_recording(
            audio="a.mp3",
            division="torah",
            section="bereshit",
            section_title="Bereshit",
            unit="miketz",
            unit_title="Miketz",
            part="2",
        ).part
        part.name = "Miketz"
        part.save()
        self.pages["parasha"] = "/parasha-study/perakim/bereshit/miketz/"
        make_recording(
            audio="a.mp3",
            division="talmud",
            segment="moed",
            section="shabbat",
            section_title="Shabbat",
            unit="5",
        )
        self.pages["talmud"] = "/talmud-study/dapim/moed/shabbat/5/"
        named = make_recording(
            audio="a.mp3",
            division="mishna",
            segment="zeraim",
            section="berachot",
            section_title="Berachot",
            unit="1",
            part="1",
        )
        named.part.name = "Mishna"
        named.part.save()
        make_recording(
            audio="a.mp3",
            division="mishna",
            segment="zeraim",
            section="berachot",
            section_title="Berachot",
            unit="1",
            part="2",
        )
        self.pages["mishna"] = "/mishna-study/perek/zeraim/berachot/1/"
        make_recording(
            audio="a.mp3",
            division="parasha",
            segment="plus",
            section="bereshit",
            section_title="Bereshit",
            unit="miketz",
            unit_title="Miketz",
        )
        self.pages["parasha plus"] = "/parasha-plus-study/sefarim/plus/bereshit/"

    def test_no_card_says_now_playing(self) -> None:
        for name, url in self.pages.items():
            with self.subTest(page=name):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "Now Playing")

    def test_the_heading_is_just_the_name(self) -> None:
        for name, url, heading in (
            ("tanach", self.pages["tanach"], "Perek 3"),
            ("parasha", self.pages["parasha"], "Miketz 2"),
            ("talmud", self.pages["talmud"], "Daf 5"),
            ("mishna", self.pages["mishna"], "Mishna"),
            ("parasha plus", self.pages["parasha plus"], "Miketz"),
        ):
            with self.subTest(page=name):
                self.assertContains(
                    self.client.get(url),
                    f'<h4 class="grey-text text-darken-4">{heading}</h4>',
                )

    def test_no_card_has_an_empty_heading(self) -> None:
        for name, url in self.pages.items():
            with self.subTest(page=name):
                html = self.client.get(url).content.decode()
                self.assertNotRegex(html, r'<h4 class="grey-text[^>]*>\s*</h4>')

    def test_a_mishna_without_a_part_name_has_no_heading(self) -> None:
        html = self.client.get(self.pages["mishna"]).content.decode()
        # The named mishna has an audio and a video heading; the unnamed one none
        self.assertEqual(html.count('<h4 class="grey-text'), 2)

    def test_the_dock_title_stays_the_page_title(self) -> None:
        response = self.client.get(self.pages["tanach"])
        self.assertContains(response, 'data-title="Sefer Yehoshua Perek 3"')
        self.assertContains(response, 'aria-label="Now playing"')

    def test_without_a_page_title_the_dock_title_is_the_trimmed_name(self) -> None:
        player = {"now_playing": "Miketz ", "audio": "a.mp3", "teacher": ""}
        html = render_to_string("web/partials/audio_player.html", {"player": player})
        self.assertIn('data-title="Miketz"', html)
        self.assertIn(">Miketz</h4>", html)

    def test_a_blank_name_renders_no_heading(self) -> None:
        for name in ("", "  ", None):
            with self.subTest(name=name):
                player = {"now_playing": name, "audio": "a.mp3", "teacher": ""}
                html = render_to_string(
                    "web/partials/audio_player.html", {"player": player}
                )
                self.assertNotIn("<h4", html)
