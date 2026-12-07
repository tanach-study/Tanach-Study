"""Spec 31: the sefer page's introduction, the page of intros, and the sefer
summaries packet."""

from django.test import TestCase, override_settings

from tssite.content.api import (
    BookIntro,
    ExternalLink,
    ExternalResource,
    Language,
    PerekSummary,
    Status,
)
from tssite.library.api import Book, Unit
from tssite.testing import CDN_STORAGE, make_recording
from web.templatetags.web_tags import bidi

ON = override_settings(PRINT_CENTER_ENABLED=True, **CDN_STORAGE)


class SeferPageTests(TestCase):
    def setUp(self) -> None:
        self.first = make_recording(
            division="ketuvim",
            section="ruth",
            section_title="Ruth",
            unit="1",
            audio="a/1.mp3",
        )
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="2"
        )
        self.book = Book.objects.get(slug="ruth")

    def intro(self, **fields: object) -> BookIntro:
        values: dict[str, object] = {
            "book": self.book,
            "language": Language.ENGLISH,
            "summary": "A story of loyalty in the days of the judges.",
            "body": "First paragraph.\n\nSecond paragraph.",
            "timeline": "Days of the Shoftim | The famine\nKing David | Her great-grandson",
            "key_people": "Ruth | The Moabite who stays\nBoaz | The redeemer",
            "map_url": "https://example.org/map",
            "status": Status.PUBLISHED,
        }
        values.update(fields)
        return BookIntro.objects.create(**values)

    def test_a_sefer_with_no_intro_renders_without_the_block(self) -> None:
        response = self.client.get("/tanach-study/sefarim/ruth/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "About this sefer")
        self.assertContains(response, "Perek 1")
        self.assertContains(response, "רות")  # the Hebrew name beside the title

    def test_a_published_intro_shows_summary_timeline_people_and_map(self) -> None:
        self.intro()
        response = self.client.get("/tanach-study/sefarim/ruth/")
        self.assertContains(response, "About this sefer")
        self.assertContains(response, "A story of loyalty in the days of the judges.")
        self.assertContains(response, "<p>Second paragraph.</p>", html=True)
        self.assertContains(response, '<th scope="row">King David</th>', html=True)
        self.assertContains(response, '<th scope="row">Boaz</th>', html=True)
        self.assertContains(
            response, 'href="https://example.org/map" target="_blank" rel="noopener"'
        )
        self.assertContains(response, 'href="/tanach-study/intros/#ruth"')

    def test_a_draft_intro_is_never_shown(self) -> None:
        self.intro(status=Status.DRAFT)
        self.assertNotContains(
            self.client.get("/tanach-study/sefarim/ruth/"), "About this sefer"
        )

    def test_a_hebrew_intro_reads_right_to_left_and_english_comes_first(self) -> None:
        self.intro(
            language=Language.HEBREW,
            summary="סיפור של נאמנות",
            body="",
            timeline="",
            key_people="",
            map_url="",
        )
        response = self.client.get("/tanach-study/sefarim/ruth/")
        self.assertContains(response, '<div class="intro-body" dir="rtl">')
        self.assertContains(response, "סיפור של נאמנות")
        self.intro(
            summary="English summary.", body="", timeline="", key_people="", map_url=""
        )
        self.assertContains(
            self.client.get("/tanach-study/sefarim/ruth/"), "English summary."
        )
        self.assertNotContains(
            self.client.get("/tanach-study/sefarim/ruth/"), "סיפור של נאמנות"
        )

    def test_intro_shiurim_come_from_links_on_the_book(self) -> None:
        self.intro()
        resource = ExternalResource.objects.create(
            key="herzog", name="Herzog College", credit="Herzog College"
        )
        for url, synopsis, status in (
            ("https://example.org/ruth-intro", "Why does Ruth stay?", Status.PUBLISHED),
            ("https://example.org/draft", "Draft", Status.DRAFT),
            ("https://example.org/none", "", Status.PUBLISHED),
        ):
            ExternalLink.objects.create(
                resource=resource,
                book=self.book,
                url=url,
                synopsis=synopsis,
                title="Ruth: an overview",
                status=status,
            )
        response = self.client.get("/tanach-study/sefarim/ruth/")
        self.assertContains(
            response,
            'href="https://example.org/ruth-intro" target="_blank" rel="noopener"',
        )
        self.assertContains(response, "Why does Ruth stay?")
        self.assertNotContains(response, "example.org/draft")
        self.assertNotContains(response, "example.org/none")

    def test_the_perakim_carry_the_recording_for_the_progress_script(self) -> None:
        response = self.client.get("/tanach-study/sefarim/ruth/")
        self.assertContains(response, f'data-recording-id="{self.first.pk}"')
        self.assertContains(response, "sefer.js")
        # nothing personal is in the page itself
        self.assertNotContains(response, "is-learned")


class IntrosPageTests(TestCase):
    def test_every_sefer_in_order_with_coming_soon_for_the_rest(self) -> None:
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        )
        make_recording(section="shofetim", section_title="Shofetim", unit="1")
        book = Book.objects.get(slug="shofetim")
        BookIntro.objects.create(
            book=book,
            summary="Heroes and failures.",
            body="Longer text.",
            status=Status.PUBLISHED,
        )
        response = self.client.get("/tanach-study/intros/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<article", count=34)
        self.assertContains(response, "Introduction coming soon.", count=33)
        self.assertContains(response, "Heroes and failures.")
        body = response.content.decode()
        order = [
            body.index(f'id="{slug}"')
            for slug in (
                "yehoshua",
                "shofetim",
                "yeshayahu",
                "hoshea",
                "tehillim",
                "nehemya",
            )
        ]
        self.assertEqual(order, sorted(order))
        # only a sefer with classes links to its page
        self.assertContains(response, 'href="/tanach-study/sefarim/shofetim/"')
        self.assertNotContains(response, 'href="/tanach-study/sefarim/yeshayahu/"')

    def test_a_draft_is_not_listed(self) -> None:
        make_recording(section="shofetim", unit="1")
        BookIntro.objects.create(
            book=Book.objects.get(slug="shofetim"),
            summary="Hidden.",
            status=Status.DRAFT,
        )
        self.assertNotContains(self.client.get("/tanach-study/intros/"), "Hidden.")


class SeferPacketTests(TestCase):
    def setUp(self) -> None:
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        )
        self.book = Book.objects.get(slug="ruth")

    def test_it_is_off_until_the_print_decision(self) -> None:
        self.assertEqual(self.client.get("/print/sefer/ruth/").status_code, 404)

    @ON
    def test_ruth_prints_a_cover_and_four_perakim(self) -> None:
        response = self.client.get("/print/sefer/ruth/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<section class="sheet', count=5)  # cover + 4
        self.assertContains(response, "Sefer Ruth")
        self.assertContains(response, 'data-perek="4"')
        self.assertNotContains(response, 'data-perek="5"')
        self.assertContains(response, "No summary of this perek yet.", count=4)
        self.assertContains(response, "http://testserver/tanach-study/perakim/ruth/3/")
        self.assertContains(response, '<meta name="robots" content="noindex">')

    @ON
    def test_with_an_intro_there_is_one_more_page_and_summaries_fill_theirs(
        self,
    ) -> None:
        BookIntro.objects.create(
            book=self.book,
            summary="Loyalty.",
            body="Para one.",
            timeline="Judges | famine",
            key_people="Boaz | redeemer",
            status=Status.PUBLISHED,
        )
        unit = Unit.objects.get(book=self.book, slug="1")
        PerekSummary.objects.create(
            unit=unit,
            language=Language.ENGLISH,
            body="Naomi returns with Ruth.",
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )
        response = self.client.get("/print/sefer/ruth/")
        self.assertContains(response, '<section class="sheet', count=6)
        self.assertContains(response, "About Ruth")
        self.assertContains(response, "Naomi returns with Ruth.")
        self.assertContains(response, "No summary of this perek yet.", count=3)

    @ON
    def test_the_hebrew_passes_through_print_safe(self) -> None:
        BookIntro.objects.create(
            book=self.book,
            language=Language.HEBREW,
            summary="ויאמר יהוה אל משה",
            body="וידבר יהוה",
            status=Status.PUBLISHED,
        )
        unit = make_recording(division="ketuvim", section="ruth", unit="2").part.unit
        PerekSummary.objects.create(
            unit=unit,
            language=Language.HEBREW,
            body="ויאמר יהוה",
            source_name="Tanach Study",
            status=Status.PUBLISHED,
        )
        body = self.client.get("/print/sefer/ruth/").content.decode()
        self.assertNotIn("יהוה", body)
        self.assertIn("ה׳", body)

    @ON
    def test_an_unknown_sefer_is_a_404(self) -> None:
        self.assertEqual(self.client.get("/print/sefer/nope/").status_code, 404)


class MixedLanguageTextTests(TestCase):
    """An English paragraph with Hebrew words in it: each Hebrew run is isolated,
    or the numbers and punctuation beside it come out in the wrong order."""

    def test_each_hebrew_run_in_english_text_is_isolated(self) -> None:
        self.assertEqual(
            bidi("The book of פרקים 3–16 and בבא בתרא י״ד ב–ט״ו א, שמואל."),
            'The book of <bdi lang="he">פרקים</bdi> 3–16 and '
            '<bdi lang="he">בבא בתרא י״ד ב–ט״ו א</bdi>, <bdi lang="he">שמואל</bdi>.',
        )

    def test_text_in_one_language_is_only_escaped(self) -> None:
        self.assertEqual(bidi("פרקים 3–16"), "פרקים 3–16")
        self.assertEqual(bidi("A <b>& B"), "A &lt;b&gt;&amp; B")
        self.assertEqual(
            bidi("<script> שופטים"), '&lt;script&gt; <bdi lang="he">שופטים</bdi>'
        )

    def test_the_sefer_page_isolates_the_hebrew_in_its_intro(self) -> None:
        make_recording(
            division="ketuvim", section="ruth", section_title="Ruth", unit="1"
        )
        BookIntro.objects.create(
            book=Book.objects.get(slug="ruth"),
            language=Language.ENGLISH,
            summary="Sefer רות in the days of the שופטים.",
            body="The sefer has four פרקים 1–4.",
            timeline="After שופטים | Ruth's story",
            key_people="נעמי | Ruth's mother-in-law",
            status=Status.PUBLISHED,
        )
        html = self.client.get("/tanach-study/sefarim/ruth/").content.decode()
        self.assertIn('Sefer <bdi lang="he">רות</bdi> in the days', html)
        self.assertIn('four <bdi lang="he">פרקים</bdi> 1–4', html)
        self.assertIn('After <bdi lang="he">שופטים</bdi>', html)
        self.assertIn("<td>Ruth&#x27;s mother-in-law</td>", html)
