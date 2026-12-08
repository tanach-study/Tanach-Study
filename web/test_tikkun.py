"""Spec 37: the תיקון view."""

import re

from django.test import SimpleTestCase, TestCase, override_settings

from tssite.catalog.api import catalog, torah
from tssite.library.api import scroll_letters, texts
from tssite.testing import CDN_STORAGE, make_recording

# Vayeshev (Bereshit 37:1 to 40:23) in six parts: (start chapter, start verse, end chapter, end verse)
VAYESHEV = [
    (37, 1, 37, 22),
    (37, 23, 38, 30),
    (39, 1, 39, 6),
    (39, 7, 39, 23),
    (40, 1, 40, 8),
    (40, 9, 40, 23),
]


def make_part(
    unit: str, number: int, span: tuple[int, int, int, int], teacher: object = None
) -> None:
    recording = make_recording(
        division="torah",
        section="bereshit",
        section_title="Bereshit",
        unit=unit,
        part=str(number),
        audio=f"/a{unit}{number}.mp3",
    )
    part = recording.part
    part.start_chapter, part.start_verse = str(span[0]), str(span[1])
    part.end_chapter, part.end_verse = str(span[2]), str(span[3])
    part.save()


def plain_paragraphs(html: str) -> list[str]:
    """The text of each plain-column verse, without its number and markup."""
    found = re.findall(r'<p class="tikkun-plain"[^>]*>(.*?)</p>', html, re.S)
    return [
        re.sub(
            r"<[^>]+>",
            "",
            re.sub(
                r'<span class="vnum">.*?</span>',
                "",
                re.sub(r"<br[^>]*>", " ", p),
                flags=re.S,
            ),
        ).strip()
        for p in found
    ]


def only_letters(text: str) -> bool:
    return all(c == " " or "\u05d0" <= c <= "\u05ea" for c in text)


class ScrollLettersTests(SimpleTestCase):
    def test_the_plain_column_has_only_letters_and_spaces(self) -> None:
        checked = 0
        for name in ("torah",):
            for book in texts.load_teamim_file(name).values():
                for chapter in book.hebrew:
                    for verse in chapter:
                        plain = scroll_letters(verse)
                        self.assertTrue(only_letters(plain), plain)
                        self.assertNotIn("\u05c3", plain)  # no sof pasuk
                        self.assertNotIn("\u05be", plain)  # no maqaf
                        checked += 1
        self.assertEqual(checked, 5846)

    def test_a_maqaf_becomes_the_space_a_scroll_has(self) -> None:
        self.assertEqual(scroll_letters("בְּרֵאשִׁ֖ית־בָּרָ֣א אֱלֹהִ֑ים׃"), "בראשית ברא אלהים")

    def test_the_ketiv_is_written_not_the_qere(self) -> None:
        text = "וְשָׁ֥ב שְׁבִיתָֽם׃"
        self.assertEqual(scroll_letters(text, (("שבותם", "שְׁבִיתָֽם"),)), "ושב שבותם")

    def test_a_verse_keeps_its_words(self) -> None:
        verse = texts.load_teamim_file("torah")["bereshit"].hebrew[0][0]
        self.assertEqual(scroll_letters(verse), "בראשית ברא אלהים את השמים ואת הארץ")


@override_settings(**CDN_STORAGE)
class TikkunPageTests(TestCase):
    def setUp(self) -> None:
        for number, span in enumerate(VAYESHEV, start=1):
            make_part("vayeshev", number, span)

    def test_the_parts_have_the_ranges_of_the_parasha_page(self) -> None:
        lessons = torah.parasha_records("bereshit", "vayeshev")
        found = torah.tikkun_parts(lessons)
        self.assertEqual([n for n, _p, _r in found], [1, 2, 3, 4, 5, 6])
        for (_n, lesson, span), expected in zip(found, VAYESHEV, strict=True):
            self.assertEqual(span, torah.part_range(lesson))
            self.assertEqual(span, (expected[0], expected[2], expected[3]))

    def test_a_part_shows_its_own_verses_only(self) -> None:
        rows = torah.tikkun_rows(
            "bereshit", torah.parasha_records("bereshit", "vayeshev"), 2
        )
        self.assertEqual((rows[0]["chapter"], rows[0]["number"]), (37, 23))
        self.assertEqual((rows[-1]["chapter"], rows[-1]["number"]), (38, 30))
        self.assertEqual(len(rows), (36 - 23 + 1) + 30)

    def test_the_whole_parasha_is_all_six_parts(self) -> None:
        rows = torah.tikkun_rows(
            "bereshit", torah.parasha_records("bereshit", "vayeshev"), None
        )
        self.assertEqual((rows[0]["chapter"], rows[0]["number"]), (37, 1))
        self.assertEqual((rows[-1]["chapter"], rows[-1]["number"]), (40, 23))
        self.assertEqual(len(rows), 36 + 30 + 23 + 23)

    def test_the_page_has_both_columns_the_toggle_and_the_parts(self) -> None:
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayeshev/tikkun/?part=6"
        ).content.decode()
        self.assertEqual(len(re.findall(r'data-col="plain"', html)), 15)
        self.assertEqual(len(re.findall(r'data-col="marks"', html)), 15)
        for needle in (
            "data-tikkun-toggle",
            "data-tikkun-flip",
            "Part 1",
            "Part 6",
            "tikkun.js",
            "CC BY-SA 4.0",
            "פרק מ׳",
        ):
            self.assertIn(needle, html)
        self.assertIn('aria-current="page" class="is-on">Part 6', html)

    def test_the_plain_column_of_the_page_is_letters_only(self) -> None:
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayeshev/tikkun/"
        ).content.decode()
        plain = re.findall(
            r'data-col="plain"><span class="vnum">[^<]*</span> ([^<]*)', html
        )
        self.assertEqual(len(plain), 112)
        self.assertTrue(all(only_letters(p) for p in plain))

    def test_a_petucha_and_a_setuma_are_spaces_in_the_plain_column(self) -> None:
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayeshev/tikkun/"
        ).content.decode()
        self.assertIn('data-mark="petucha"', html)
        self.assertIn("setuma-gap", html)

    def test_an_unknown_part_is_the_whole_parasha(self) -> None:
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayeshev/tikkun/?part=9"
        ).content.decode()
        self.assertEqual(len(re.findall(r'data-col="plain"', html)), 112)

    def test_unknown_parashot_are_404(self) -> None:
        self.assertEqual(
            self.client.get(
                "/parasha-study/perakim/bereshit/nowhere/tikkun/"
            ).status_code,
            404,
        )

    def test_the_parasha_page_links_to_it(self) -> None:
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayeshev/"
        ).content.decode()
        self.assertIn('href="/parasha-study/perakim/bereshit/vayeshev/tikkun/"', html)

    def test_a_parasha_with_no_ranges_has_no_tikkun(self) -> None:
        make_recording(
            division="torah", section="shemot", unit="shemot", part="1", audio="/b.mp3"
        )
        self.assertEqual(
            self.client.get("/parasha-study/perakim/shemot/shemot/tikkun/").status_code,
            404,
        )

    def test_a_petucha_inside_a_verse_breaks_the_line_in_the_plain_column(self) -> None:
        make_part("vayishlach", 1, (35, 21, 35, 29))
        html = self.client.get(
            "/parasha-study/perakim/bereshit/vayishlach/tikkun/"
        ).content.decode()
        verse = re.findall(r'<p class="tikkun-plain"[^>]*>(.*?)</p>', html, re.S)[1]
        self.assertEqual(verse.count('class="petucha-break"'), 1)
        self.assertEqual(plain_paragraphs(html)[1].split()[13], "ישראל")
        marked = re.findall(r'<p class="tikkun-marks"[^>]*>(.*?)</p>', html, re.S)[1]
        self.assertEqual(marked.count('class="pmark"'), 1)

    def test_a_ketiv_is_written_in_the_plain_column(self) -> None:
        make_part("noach", 1, (8, 1, 8, 22))
        html = self.client.get(
            "/parasha-study/perakim/bereshit/noach/tikkun/"
        ).content.decode()
        row = html.split("הוצא")[0]
        self.assertIn('data-col="plain"', row)
        plain = re.findall(
            r'data-col="plain"><span class="vnum">[^<]*</span> ([^<]*)', html
        )
        self.assertTrue(any("הוצא" in p for p in plain))
        self.assertFalse(any("היצא" in p for p in plain))
        marks = re.findall(
            r'data-col="marks"><span class="vnum">[^<]*</span> ([^<]*)', html
        )
        self.assertTrue(any("הַיְצֵ" in m for m in marks))
        self.assertIsNotNone(catalog)
