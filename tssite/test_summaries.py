import datetime
import io
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase

from tssite.library.api import PerekSummary, SummaryStatus, Unit, summaries
from tssite.people.api import Teacher
from tssite.testing import make_recording

NACH = ("neviim_rishonim", "ketuvim")

# Test fixtures only: not real summaries from the group.
TEST_TEXT = (
    "TEST FIXTURE: first paragraph with *bold* and _italic_ words.\n"
    "\n"
    "TEST FIXTURE: second paragraph."
)


def _csv(*rows: str) -> io.StringIO:
    return io.StringIO("date,sefer,perek,language,text,url\n" + "\n".join(rows))


class ViewTests(TestCase):
    def setUp(self) -> None:
        unit = make_recording(unit="2").part.unit
        self.summary = PerekSummary.objects.create(unit=unit, body=TEST_TEXT)

    def test_formats_and_escapes(self) -> None:
        self.summary.body = "<script>x</script> *bold*"
        view = summaries.view_of(self.summary)
        self.assertEqual(
            view.lead, ["&lt;script&gt;x&lt;/script&gt; <strong>bold</strong>"]
        )
        self.assertEqual(view.more, [])

    def test_links_become_links(self) -> None:
        self.summary.body = (
            "See https://www.sefaria.org/Joshua.1?lang=bi&a=1. And <b>this</b>."
        )
        (html,) = summaries.view_of(self.summary).lead
        self.assertEqual(
            html,
            'See <a href="https://www.sefaria.org/Joshua.1?lang=bi&amp;a=1" '
            'rel="noopener nofollow" target="_blank">'
            "https://www.sefaria.org/Joshua.1?lang=bi&amp;a=1</a>. "
            "And &lt;b&gt;this&lt;/b&gt;.",
        )

    def test_a_link_cannot_break_out_of_its_attribute(self) -> None:
        self.summary.body = 'https://x.example/"onmouseover="alert(1)'
        (html,) = summaries.view_of(self.summary).lead
        self.assertNotIn('"onmouseover', html)

    def test_heading_line_is_the_title(self) -> None:
        self.summary.body = (
            "Yehoshua Chapter 1 | *Between Moshe and Yehoshua*\n\n"
            "First paragraph.\n\nSecond paragraph.\n\nThird paragraph."
        )
        view = summaries.view_of(self.summary)
        self.assertEqual(
            view.title,
            "Yehoshua Chapter 1 | <strong>Between Moshe and Yehoshua</strong>",
        )
        # The title and the first paragraph show; the rest fold
        self.assertEqual(view.lead, ["First paragraph."])
        self.assertEqual(view.more, ["Second paragraph.", "Third paragraph."])

    def test_no_title_without_a_blank_line_or_when_too_long(self) -> None:
        for body in (
            "First line.\nSecond line.",
            "Only one paragraph.",
            "Yehoshua 1 | " + "x" * 160 + "\n\nBody.",
            "In Psalm 121, the mountains are an obstacle.\n\nBody.",
            "A first paragraph that is not a heading.\n\nBody.",
        ):
            self.summary.body = body
            with self.subTest(body=body[:20]):
                self.assertIsNone(summaries.view_of(self.summary).title)

    def test_the_groups_heading_forms_are_titles(self) -> None:
        for heading in (
            "Yehoshua Chapters 15–16: Title",
            "Melakhim II Chapter 7 — A Day of Good News",
            "Tehillim Psalms 148-149 | Title",
            "Shemuel II 7 – The Covenant",
            "Yirmiyahu Chapter 12",
            "Sefer Ovadia | Yehuda and Edom",
        ):
            self.summary.body = f"{heading}\n\nBody."
            with self.subTest(heading=heading):
                self.assertEqual(summaries.view_of(self.summary).title, heading)

    def test_short_summary_is_all_lead(self) -> None:
        view = summaries.view_of(self.summary)
        self.assertEqual(len(view.lead), 2)
        self.assertEqual(view.more, [])
        self.assertIn("<em>italic</em>", view.lead[0])

    def test_long_summary_folds_after_the_lead(self) -> None:
        self.summary.body = "\n".join(f"Paragraph {n}." for n in range(1, 6))
        view = summaries.view_of(self.summary)
        self.assertEqual(view.lead, ["Paragraph 1.", "Paragraph 2."])
        self.assertEqual(view.more, ["Paragraph 3.", "Paragraph 4.", "Paragraph 5."])

    def test_hebrew_is_rtl(self) -> None:
        self.summary.language = "he"
        self.assertEqual(summaries.view_of(self.summary).direction, "rtl")

    def test_only_published_are_listed(self) -> None:
        self.assertEqual(summaries.summaries_for_perek("yehoshua", "2", NACH), [])
        summaries.publish([self.summary])
        self.assertEqual(len(summaries.summaries_for_perek("yehoshua", "2", NACH)), 1)
        self.assertEqual(summaries.summaries_for_perek("yehoshua", "3", NACH), [])
        self.assertEqual(summaries.summaries_for_perek("yehoshua", "2", ("x",)), [])

    def test_publish_and_unpublish(self) -> None:
        self.assertEqual(summaries.publish([self.summary]), 1)
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.status, SummaryStatus.PUBLISHED)
        self.assertIsNotNone(self.summary.published_at)
        self.assertEqual(summaries.publish([self.summary]), 0)
        self.assertEqual(summaries.unpublish([self.summary]), 1)
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.status, SummaryStatus.DRAFT)


class ImportTests(TestCase):
    def setUp(self) -> None:
        make_recording(unit="1")
        make_recording(unit="2")

    def test_creates_drafts(self) -> None:
        report = summaries.import_csv(
            _csv(
                '2026-12-20,yehoshua,1,en,"TEST FIXTURE one",https://example.org/1',
                "2026-12-20,Yehoshua,1,he,TEST FIXTURE עברית,",
                ",yehoshua,2,english,TEST FIXTURE two,",
            ),
            NACH,
        )
        self.assertEqual((report.created, report.updated), (3, 0))
        self.assertEqual(report.problems, [])
        row = PerekSummary.objects.get(unit__slug="1", language="en")
        self.assertEqual(row.status, SummaryStatus.DRAFT)
        self.assertEqual(row.posted_on, datetime.date(2026, 12, 20))
        self.assertEqual(row.source_url, "https://example.org/1")
        self.assertIsNone(PerekSummary.objects.get(unit__slug="2").posted_on)

    def test_publish_flag(self) -> None:
        summaries.import_csv(
            _csv(",yehoshua,1,en,TEST FIXTURE,"), NACH, publish_rows=True
        )
        row = PerekSummary.objects.get()
        self.assertEqual(row.status, SummaryStatus.PUBLISHED)
        self.assertIsNotNone(row.published_at)

    def test_replaces_draft_keeps_published(self) -> None:
        summaries.import_csv(_csv(",yehoshua,1,en,first,", ",yehoshua,2,en,a,"), NACH)
        summaries.publish(PerekSummary.objects.filter(unit__slug="2"))
        report = summaries.import_csv(
            _csv(",yehoshua,1,en,second,", ",yehoshua,2,en,b,"), NACH
        )
        self.assertEqual((report.updated, report.kept_published), (1, 1))
        self.assertEqual(PerekSummary.objects.get(unit__slug="1").body, "second")
        self.assertEqual(PerekSummary.objects.get(unit__slug="2").body, "a")

    def test_reports_bad_rows(self) -> None:
        report = summaries.import_csv(
            _csv(
                ",yehoshua,9,en,no such perek,",
                ",yehoshua,1,fr,bad language,",
                ",yehoshua,1,en,,",
                "20/12/2026,yehoshua,1,en,bad date,",
                ",yehoshua,1,en,bad url,not a url",
            ),
            NACH,
        )
        self.assertEqual(report.created, 0)
        self.assertEqual(len(report.problems), 5)
        self.assertIn("line 2 (yehoshua 9): no such perek", report.problems[0])
        self.assertFalse(PerekSummary.objects.exists())

    def test_wrong_header_writes_nothing(self) -> None:
        report = summaries.import_csv(io.StringIO("sefer,perek\nyehoshua,1\n"), NACH)
        self.assertEqual(
            report.problems, ["missing columns: date, language, text, url"]
        )

    def test_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "s.csv"
            path.write_text(
                "\ufeffdate,sefer,perek,language,text,url\n,yehoshua,1,en,TEST,\n",
                encoding="utf-8",
            )
            out = io.StringIO()
            call_command("import_summaries", str(path), "--publish", stdout=out)
        self.assertIn("1 created", out.getvalue())
        self.assertEqual(PerekSummary.objects.get().status, SummaryStatus.PUBLISHED)

    def test_command_missing_file(self) -> None:
        with self.assertRaises(CommandError):
            call_command("import_summaries", "/nonexistent.csv")


class PerekPageSummaryTests(TestCase):
    def setUp(self) -> None:
        unit = make_recording(unit="2").part.unit
        self.unit: Unit = unit
        self.en = PerekSummary.objects.create(
            unit=unit,
            body=TEST_TEXT,
            posted_on=datetime.date(2026, 12, 20),
            source_url="https://example.org/full",
        )

    def test_no_summary_no_card(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertNotContains(response, "Daily summary")

    def test_full_text_is_shown_with_its_date(self) -> None:
        summaries.publish([self.en])
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, "Daily summary")
        self.assertNotContains(response, "Har Etzion")
        self.assertContains(
            response, 'Posted <time datetime="2026-12-20">20 December 2026</time>'
        )
        self.assertContains(response, "second paragraph")
        self.assertContains(response, "<strong>bold</strong>")
        self.assertContains(response, 'href="https://example.org/full"')
        self.assertNotContains(response, "Read more")

    def test_long_summary_has_read_more(self) -> None:
        self.en.body = "\n".join(f"TEST paragraph {n}." for n in range(1, 6))
        self.en.save()
        summaries.publish([self.en])
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        html = response.content.decode()
        self.assertContains(response, "<summary>Read more</summary>")
        details = html[html.index('<details class="perek-summary-more">') :]
        self.assertLess(details.index("TEST paragraph 3."), details.index("</details>"))
        self.assertLess(html.index("TEST paragraph 2."), html.index("<details"))

    def test_title_is_drawn_as_a_heading(self) -> None:
        self.en.body = "Yehoshua Chapter 2 | TEST title\n\nTEST body."
        self.en.save()
        summaries.publish([self.en])
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(
            response,
            '<h4 class="perek-summary-title">Yehoshua Chapter 2 | TEST title</h4>',
        )
        self.assertNotContains(response, "<p>Yehoshua Chapter 2 | TEST title</p>")

    def test_summary_is_in_the_rail_after_the_teachers(self) -> None:
        summaries.publish([self.en])
        make_recording(
            unit="2",
            series="second",
            teacher=Teacher.objects.create(
                title="Rabbi", fname="Test", lname="Teacher"
            ),
        )
        html = self.client.get("/tanach-study/perakim/yehoshua/2/").content.decode()
        rail = html[html.index('<aside id="listen"') : html.index("</aside>")]
        self.assertIn("data-perek-summary", rail)
        self.assertLess(rail.index("perek-teachers"), rail.index("data-perek-summary"))
        self.assertEqual(html.count("data-perek-summary"), 1)

    def test_hebrew_summary_is_marked_rtl(self) -> None:
        he = PerekSummary.objects.create(unit=self.unit, language="he", body="עברית")
        summaries.publish([he])
        response = self.client.get("/tanach-study/perakim/yehoshua/2/")
        self.assertContains(response, 'lang="he" dir="rtl"')


class AdminTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_superuser("staff", "", "pw")
        self.client.force_login(self.user)
        self.summary = PerekSummary.objects.create(
            unit=make_recording(unit="1").part.unit, body="TEST FIXTURE"
        )

    def test_changelist_and_publish_action(self) -> None:
        url = "/admin/tssite/pereksummary/"
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(
            url,
            {"action": "publish", "_selected_action": [str(self.summary.id)]},
            follow=True,
        )
        self.assertContains(response, "Published 1 summaries.")
        self.summary.refresh_from_db()
        self.assertEqual(self.summary.status, SummaryStatus.PUBLISHED)

    def test_change_page(self) -> None:
        response = self.client.get(
            f"/admin/tssite/pereksummary/{self.summary.id}/change/"
        )
        self.assertEqual(response.status_code, 200)
