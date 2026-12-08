"""Spec 27: search: references, then exact Hebrew phrases, then classes and teachers."""

import json
import time

from django.test import SimpleTestCase, TestCase

from tssite.library.api import (
    BOOKS,
    hint_for,
    parse_reference,
    phrase_search,
    words_of,
)
from tssite.media.api import Recording
from tssite.people.api import Teacher
from tssite.testing import make_learner, make_recording


def places(text: str, scope: str = "tanach") -> list[str]:
    return [hit.label() for hit in phrase_search(text, scope).hits]


class ReferenceTests(SimpleTestCase):
    def labels(self, query: str) -> list[str]:
        return [r.label() for r in parse_reference(query)]

    def test_ruth_two_in_every_spelling(self) -> None:
        for query in ("Ruth 2", "רות ב", "rut 2", "RUTH  2", "רות ב׳", "רות 2"):
            self.assertEqual(self.labels(query), ["Ruth 2"], query)

    def test_shmuel_bet_three_is_second_samuel(self) -> None:
        for query in (
            "Shmuel Bet 3",
            "II Samuel 3",
            "2 Samuel 3",
            "שמואל ב ג",
            "שמואל ב׳ ג׳",
        ):
            self.assertEqual(self.labels(query), ["II Samuel 3"], query)

    def test_a_pair_with_no_number_offers_both(self) -> None:
        self.assertEqual(self.labels("Samuel 3"), ["I Samuel 3", "II Samuel 3"])
        self.assertEqual(self.labels("Kings 2"), ["II Kings"])

    def test_hebrew_letters_and_verses(self) -> None:
        self.assertEqual(self.labels("תהלים קיט"), ["Psalms 119"])
        self.assertEqual(self.labels("ישעיהו מ"), ["Isaiah 40"])
        self.assertEqual(self.labels("Deut 31:7"), ["Deuteronomy 31:7"])
        self.assertEqual(self.labels("Yehoshua 1:9"), ["Joshua 1:9"])

    def test_a_book_alone_and_a_name_that_looks_like_a_number(self) -> None:
        self.assertEqual(self.labels("Isaiah"), ["Isaiah"])
        self.assertEqual(self.labels("איוב"), ["Job"])  # (איוב also spells 19)

    def test_things_that_are_not_references(self) -> None:
        for query in ("Genesis 51", "Ruth 9", "Joshua 1:99", "the cat", "", "חזק ואמץ"):
            self.assertEqual(self.labels(query), [], query)

    def test_every_book_is_found_by_its_english_and_hebrew_name(self) -> None:
        self.assertEqual(len(BOOKS), 39)
        for book in BOOKS:
            for name in (book.english, book.hebrew):
                found = [r.book.key for r in parse_reference(f"{name} 1")]
                self.assertIn(book.key, found, name)


class PhraseTests(SimpleTestCase):
    def test_chazak_ve_ematz_is_where_the_mockup_says(self) -> None:
        self.assertEqual(
            places("חזק ואמץ"),
            [
                "Deuteronomy 31:7",
                "Deuteronomy 31:23",
                "Joshua 1:6",
                "Joshua 1:7",
                "Joshua 1:9",
                "Joshua 1:18",
                "Isaiah 28:2",
                "I Chronicles 22:13",
                "I Chronicles 28:20",
            ],
        )

    def test_pointed_and_unpointed_give_the_same_places(self) -> None:
        self.assertEqual(places("חֲזַק וֶאֱמָץ"), places("חזק ואמץ"))
        self.assertEqual(places("חזק  ואמץ "), places("חזק ואמץ"))

    def test_the_matched_words_are_marked_in_the_pointed_text(self) -> None:
        hit = phrase_search("חזק ואמץ").hits[2]
        self.assertEqual(hit.label(), "Joshua 1:6")
        marked = hit.html.split("</mark>")[0].removeprefix("<mark>")
        self.assertTrue(hit.html.startswith("<mark>"))
        self.assertEqual(hit.html.count("<mark>"), 1)
        self.assertEqual(words_of(marked), ["חזק", "ואמץ"])
        self.assertNotEqual(marked, "חזק ואמץ")  # still pointed, as written
        longer = phrase_search("חזק ואמץ").hits[3]
        self.assertTrue(longer.html.startswith("רַק <mark>"))  # "only be strong…"

    def test_maqaf_is_a_word_break(self) -> None:
        self.assertIn("Exodus 20:2", places("אשר הוצאתיך"))
        self.assertTrue(places("את הארץ"))  # את־הארץ in the text

    def test_whole_words_only(self) -> None:
        self.assertEqual(places("חזק ואמצ"), [])

    def test_scopes(self) -> None:
        self.assertEqual(
            places("חזק ואמץ", "torah"), ["Deuteronomy 31:7", "Deuteronomy 31:23"]
        )
        self.assertEqual(
            places("חזק ואמץ", "ketuvim"), ["I Chronicles 22:13", "I Chronicles 28:20"]
        )
        self.assertEqual(len(places("חזק ואמץ", "neviim")), 5)
        self.assertEqual(places("חזק ואמץ", "nonsense"), [])

    def test_the_divine_name_matches(self) -> None:
        self.assertTrue(places("יהוה אלהיך"))
        self.assertTrue(places("יְהוָה אֱלֹהֶיךָ"))

    def test_a_common_word_alone_is_refused_with_a_hint(self) -> None:
        self.assertIn("too common", hint_for("את") or "")
        self.assertIn("too common", hint_for("חזק") or "")
        self.assertIsNone(hint_for("חזק ואמץ"))  # two words
        self.assertIsNone(hint_for("אלהים"))  # one word of four letters or more
        self.assertIn("Hebrew", hint_for("English only") or "")

    def test_the_total_is_kept_when_the_list_is_capped(self) -> None:
        result = phrase_search("יהוה אל")
        self.assertGreaterEqual(result.total, len(result.hits))

    def test_speed(self) -> None:
        phrase_search("x")  # (nothing, cheap)
        started = time.perf_counter()
        phrase_search("חזק ואמץ")
        first = time.perf_counter() - started
        if first > 2:
            self.skipTest(f"the index took {first:.1f}s to build here")
        started = time.perf_counter()
        phrase_search("חזק ואמץ")
        self.assertLess(time.perf_counter() - started, 0.1)


class SearchPageTests(TestCase):
    def setUp(self) -> None:
        self.sephardic = Teacher.objects.create(
            title="Rabbi",
            fname="Yaakov",
            lname="Mizrahi",
            short_bio="",
            long_bio="",
            tradition=Teacher.Tradition.SEPHARDIC,
        )
        self.ashkenazic = Teacher.objects.create(
            title="Rabbi",
            fname="Yosef",
            lname="Kantor",
            short_bio="",
            long_bio="",
            tradition=Teacher.Tradition.ASHKENAZIC,
        )
        self.ashk = make_recording(unit="1", teacher=self.ashkenazic)
        self.seph = make_recording(unit="1", teacher=self.sephardic, series="second")
        Recording.objects.filter(pk=self.ashk.pk).update(
            description="Joshua is told to be strong and courageous.",
            topics=["courage", "leadership"],
        )
        Recording.objects.filter(pk=self.seph.pk).update(
            description="A second look at the courage of Yehoshua."
        )

    def test_a_reference_goes_straight_to_the_perek(self) -> None:
        for query, target in (
            ("Ruth 2", "/tanach-study/perakim/ruth/2/"),
            ("רות ב", "/tanach-study/perakim/ruth/2/"),
            ("rut 2", "/tanach-study/perakim/ruth/2/"),
            ("Shmuel Bet 3", "/tanach-study/perakim/shemuel2/3/"),
        ):
            response = self.client.get("/search/", {"q": query})
            self.assertRedirects(response, target, fetch_redirect_response=False)

    def test_a_book_alone_is_offered_not_forced(self) -> None:
        response = self.client.get("/search/", {"q": "Yehoshua"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/tanach-study/sefarim/yehoshua/")

    def test_a_torah_reference_goes_to_sefaria_in_a_card(self) -> None:
        response = self.client.get("/search/", {"q": "Deut 31:7"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sefaria.org/Deuteronomy.31")

    def test_a_phrase_shows_each_place_and_the_class_that_teaches_it(self) -> None:
        response = self.client.get("/search/", {"q": "חזק ואמץ"})
        self.assertContains(response, "9 places")
        self.assertContains(response, "<mark>חֲזַק וֶאֱמָץ</mark>", html=False)
        self.assertContains(response, "Joshua 1:9")
        # the class of Joshua 1: the Sephardic teacher's, though the other came first
        self.assertContains(response, "with Rabbi Yaakov Mizrahi")
        self.assertNotContains(response, "with Rabbi Yosef Kantor")
        self.assertContains(response, "sefaria.org/search")

    def test_the_phrase_page_has_scopes(self) -> None:
        response = self.client.get(
            "/search/phrase/", {"q": "חזק ואמץ", "scope": "torah"}
        )
        self.assertContains(response, "2 places in Torah")
        self.assertContains(response, "Deuteronomy 31:7")
        self.assertNotContains(response, "Joshua 1:6")
        self.assertEqual(
            self.client.get("/search/phrase/", {"q": "x", "scope": "bad"}).status_code,
            404,
        )

    def test_a_short_phrase_is_refused_with_a_hint(self) -> None:
        response = self.client.get("/search/", {"q": "את"})
        self.assertContains(response, "too common to search for")

    def test_a_book_and_a_phrase_search_only_that_book(self) -> None:
        response = self.client.get("/search/", {"q": "Yehoshua חזק ואמץ"})
        self.assertContains(response, "4 places in Joshua")
        self.assertNotContains(response, "Deuteronomy 31:7")

    def test_classes_by_description_topic_and_teacher_sephardic_first(self) -> None:
        for query in ("courage", "leadership strong", "Kantor"):
            response = self.client.get("/search/", {"q": query})
            self.assertContains(
                response, "/tanach-study/perakim/yehoshua/1/", msg_prefix=query
            )
        body = self.client.get("/search/", {"q": "courage"}).content.decode()
        self.assertLess(body.index("Yaakov Mizrahi"), body.index("Yosef Kantor"))

    def test_teachers_by_name(self) -> None:
        response = self.client.get("/search/", {"q": "mizrahi"})
        self.assertContains(response, "Teachers")
        self.assertContains(response, "Rabbi Yaakov Mizrahi")

    def test_nothing_found(self) -> None:
        response = self.client.get("/search/", {"q": "zzzzqq"})
        self.assertContains(response, "Nothing matches")

    def test_an_empty_search_gives_the_box(self) -> None:
        response = self.client.get("/search/")
        self.assertContains(response, 'name="q"')
        self.assertContains(response, 'dir="auto"')

    def test_everyone_gets_the_same_page_and_it_is_not_indexed(self) -> None:
        anonymous = self.client.get("/search/", {"q": "courage"})
        self.client.force_login(make_learner("dina"))
        signed_in = self.client.get("/search/", {"q": "courage"})
        self.assertEqual(anonymous.content, signed_in.content)
        self.assertEqual(anonymous["X-Robots-Tag"], "noindex")
        self.assertContains(anonymous, '<meta name="robots" content="noindex">')
        self.assertIn("public", anonymous["Cache-Control"])
        self.assertEqual(
            self.client.get("/search/suggest/", {"q": "ru"})["X-Robots-Tag"], "noindex"
        )

    def test_the_box_is_in_the_top_bar(self) -> None:
        response = self.client.get("/teachers/")
        self.assertContains(response, 'action="/search/"')

    def test_suggestions(self) -> None:
        data = json.loads(self.client.get("/search/suggest/", {"q": "Ruth 2"}).content)
        self.assertEqual(data["items"][0]["label"], "Ruth 2")
        data = json.loads(self.client.get("/search/suggest/", {"q": "mizra"}).content)
        self.assertEqual([i["kind"] for i in data["items"]], ["teacher"])
        self.assertEqual(
            json.loads(self.client.get("/search/suggest/", {"q": "r"}).content),
            {"items": []},
        )

    def test_the_perek_page_loads_the_phrase_script(self) -> None:
        response = self.client.get("/tanach-study/perakim/yehoshua/1/")
        self.assertContains(response, "phrase-select.js")
