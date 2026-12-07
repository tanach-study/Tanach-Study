"""Importing a picture by its web address (spec 41), with answers saved from the real
APIs: no network in the tests."""

import json
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from tssite.images.admin import ImageAdmin
from tssite.images.api import (
    BadSource,
    Image,
    ImageUse,
    LocalStore,
    NotFree,
    coverage,
    credit_line,
    fetch_picture,
    import_from_url,
    licence_from_name,
    parse_passage,
    starter_words,
)
from tssite.images.importers import commons_api_url, met_api_url
from tssite.library.api import parse_reference
from tssite.test_images import make_book, make_staff
from tssite.testing import make_image, make_use

DATA = Path(__file__).parent / "images" / "test_data"
GIDEON_PAGES = {
    "commons_winepress_tombah.json": (
        "https://commons.wikimedia.org/wiki/File:Ancient_winepress_near_Jerusalem,_Israel.jpg",
        "Tombah",
        "CC BY-SA 4.0",
        "CC-BY-SA-4.0",
    ),
    "commons_winepress_matson.json": (
        "https://commons.wikimedia.org/wiki/File:Various_subjects_of_archaeological_interest._A_primitive_winepress._Cut_in_sloping_rock_west_of_Hebron_road._Kilo_60-61_LOC_matpc.15696.jpg",
        "Matson Collection",
        "Public domain",
        "PD",
    ),
    "commons_threshing_floor_matson.json": (
        "https://commons.wikimedia.org/wiki/File:Mizpah._(Threshing_floor_in_foreground)_LOC_matpc.12895.jpg",
        "Matson Collection",
        "Public domain",
        "PD",
    ),
    "commons_threshing_sledge.json": (
        "https://commons.wikimedia.org/wiki/File:Threshing_sledge.jpg",
        "Eitan F איתן פרמן",
        "CC BY 3.0",
        "CC-BY-3.0",
    ),
}
MET_PAGE = "https://www.metmuseum.org/art/collection/search/247709"
LOC_PAGE = "https://www.loc.gov/item/2019700000/"


class FakeFetcher:
    """Answers from saved files; records what was asked."""

    def __init__(self, answers: dict[str, bytes]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    def get_json(self, url: str) -> bytes:
        self.asked.append(url)
        return self.answers[url]

    def get_bytes(self, url: str) -> bytes:
        self.asked.append(url)
        return b"JPEGDATA"


def fetcher_for(name: str, page: str) -> FakeFetcher:
    api = (
        commons_api_url(page)
        if "wikimedia" in page
        else met_api_url(page)
        if "metmuseum" in page
        else "https://www.loc.gov/item/2019700000/?fo=json"
    )
    return FakeFetcher({api: (DATA / name).read_bytes()})


class LicenceTests(SimpleTestCase):
    def test_free_licences_are_read(self) -> None:
        self.assertEqual(licence_from_name("CC BY-SA 4.0")[0], "CC-BY-SA-4.0")
        self.assertEqual(licence_from_name("CC BY 2.5")[0], "CC-BY-2.5")
        self.assertEqual(licence_from_name("Public domain")[0], "PD")
        self.assertEqual(licence_from_name("CC0")[0], "CC0")

    def test_non_free_licences_are_refused_with_a_reason(self) -> None:
        for name in (
            "CC BY-NC-SA 4.0",
            "CC BY-ND 2.0",
            "All rights reserved",
            "GFDL",
            "CC BY 1.0",
        ):
            with (
                self.subTest(name),
                self.assertRaisesMessage(NotFree, "not one the library accepts"),
            ):
                licence_from_name(name)


class SourceTests(SimpleTestCase):
    def test_the_four_gideon_pictures_have_the_credits_in_the_research_file(
        self,
    ) -> None:
        for name, (page, author, licence_name, key) in GIDEON_PAGES.items():
            with self.subTest(name):
                picture = fetch_picture(page, fetcher_for(name, page))
                self.assertEqual(picture.author, author)
                self.assertEqual(picture.licence_name, licence_name)
                self.assertEqual(picture.licence, key)
                self.assertEqual(picture.source_name, "Wikimedia Commons")
                self.assertTrue(
                    picture.file_url.startswith("https://upload.wikimedia.org/")
                )

    def test_the_met_is_cc0_only_for_open_access_objects(self) -> None:
        picture = fetch_picture(MET_PAGE, fetcher_for("met_object.json", MET_PAGE))
        self.assertEqual((picture.licence, picture.ref), ("CC0", "met:247709"))
        closed = json.loads((DATA / "met_object.json").read_text())
        closed["isPublicDomain"] = False
        fetcher = FakeFetcher({met_api_url(MET_PAGE): json.dumps(closed).encode()})
        with self.assertRaisesMessage(NotFree, "Open Access"):
            fetch_picture(MET_PAGE, fetcher)

    def test_the_library_of_congress_needs_a_free_rights_statement(self) -> None:
        picture = fetch_picture(LOC_PAGE, fetcher_for("loc_item.json", LOC_PAGE))
        self.assertEqual(picture.licence, "PD")
        self.assertEqual(picture.author, "Matson, G. Eric (Photographer)")
        self.assertTrue(picture.file_url.endswith("12895v.jpg"))
        record = json.loads((DATA / "loc_item.json").read_text())
        record["item"]["rights_advisory"] = ["Rights status not evaluated."]
        fetcher = FakeFetcher(
            {
                "https://www.loc.gov/item/2019700000/?fo=json": json.dumps(
                    record
                ).encode()
            }
        )
        with self.assertRaisesMessage(NotFree, "no known restrictions"):
            fetch_picture(LOC_PAGE, fetcher)

    def test_other_sites_and_other_pages_are_refused(self) -> None:
        fetcher = FakeFetcher({})
        with self.assertRaisesMessage(BadSource, "Not a source we import from"):
            fetch_picture("https://www.bibleplaces.com/photo", fetcher)
        with self.assertRaises(BadSource):
            fetch_picture(
                "https://commons.wikimedia.org/wiki/Category:Winepresses", fetcher
            )
        self.assertEqual(fetcher.asked, [])

    def test_a_commons_answer_with_a_missing_file_is_refused(self) -> None:
        page = "https://commons.wikimedia.org/wiki/File:Nothing.jpg"
        answer = json.dumps(
            {"query": {"pages": [{"title": "File:Nothing.jpg", "missing": True}]}}
        ).encode()
        with self.assertRaisesMessage(BadSource, "No such file"):
            fetch_picture(page, FakeFetcher({commons_api_url(page): answer}))


class ImportFromUrlTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()
        self.page, *_ = GIDEON_PAGES["commons_threshing_sledge.json"]
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = LocalStore(self.root)

    def run_import(self, passages: list[str]) -> tuple[Image, bool]:
        return import_from_url(
            self.page,
            fetcher_for("commons_threshing_sledge.json", self.page),
            self.store,
            passages=passages,
        )

    def test_the_picture_arrives_pending_with_its_credit_and_file(self) -> None:
        image, created = self.run_import(["Judges 6:11"])
        self.assertTrue(created)
        self.assertEqual(image.review_status, "pending")
        self.assertFalse(image.sensitive)
        self.assertEqual(
            credit_line(image).text, "Eitan F איתן פרמן · CC BY 3.0 · Wikimedia Commons"
        )
        self.assertTrue(image.cdn_key.startswith("assets/images/commons/"))
        self.assertTrue(self.store.exists(image.cdn_key))
        use = ImageUse.objects.get()
        self.assertEqual(
            (use.chapter, use.verse_start, use.status), (6, 11, "suggested")
        )

    def test_importing_again_adds_passages_but_not_a_second_picture(self) -> None:
        self.run_import(["Judges 6:11"])
        image, created = self.run_import(["Judges 6:11", "Judges 6:37-38"])
        self.assertFalse(created)
        self.assertEqual(Image.objects.count(), 1)
        self.assertEqual(image.uses.count(), 2)

    def test_a_bad_passage_or_book_imports_nothing(self) -> None:
        with self.assertRaises(BadSource):
            self.run_import(["Judges six"])
        with self.assertRaises(BadSource):
            self.run_import(["Isaiah 5:2"])  # no Isaiah in the test library
        self.assertEqual(Image.objects.count(), 0)

    def test_passages(self) -> None:
        self.assertEqual(parse_passage("Isaiah 5:2-4"), ("Isaiah", 5, 2, 4))
        self.assertEqual(parse_passage("1 Samuel 17:40"), ("I Samuel", 17, 40, 40))
        with self.assertRaises(BadSource):
            parse_passage("Judges 6:11-3")


class AdminImportTests(TestCase):
    def setUp(self) -> None:
        make_book()
        self.staff = make_staff()
        self.client.force_login(self.staff)

    def test_the_page_needs_staff(self) -> None:
        self.client.logout()
        response = self.client.get("/admin/tssite/image/import/")
        self.assertEqual(response.status_code, 302)
        User.objects.create_user("plain", password="pw")
        self.client.login(username="plain", password="pw")
        self.assertEqual(
            self.client.get("/admin/tssite/image/import/").status_code, 302
        )

    def test_a_staff_member_without_the_permission_is_refused(self) -> None:
        self.assertEqual(
            self.client.get("/admin/tssite/image/import/").status_code, 403
        )

    def test_importing_through_the_form(self) -> None:
        page = GIDEON_PAGES["commons_threshing_sledge.json"][0]
        fake = fetcher_for("commons_threshing_sledge.json", page)
        self.staff.is_superuser = True
        self.staff.save()
        patcher = mock.patch.object(ImageAdmin, "fetcher", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        with self.settings(
            LOCAL_CDN_ROOT=str(self.enterContext(tempfile.TemporaryDirectory()))
        ):
            response = self.client.post(
                "/admin/tssite/image/import/", {"url": page, "passages": "Judges 6:11"}
            )
        self.assertContains(response, "Eitan F")
        self.assertEqual(Image.objects.get().review_status, "pending")

    def test_a_refused_licence_is_shown_and_nothing_is_saved(self) -> None:
        self.staff.is_superuser = True
        self.staff.save()
        page = "https://commons.wikimedia.org/wiki/File:Closed.jpg"
        answer = json.loads((DATA / "commons_threshing_sledge.json").read_text())
        answer["query"]["pages"][0]["imageinfo"][0]["extmetadata"]["LicenseShortName"][
            "value"
        ] = "CC BY-NC 2.0"
        fake = FakeFetcher({commons_api_url(page): json.dumps(answer).encode()})
        patcher = mock.patch.object(ImageAdmin, "fetcher", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        response = self.client.post("/admin/tssite/image/import/", {"url": page})
        self.assertContains(response, "not one the library accepts")
        self.assertEqual(Image.objects.count(), 0)


class ImportImageCommandTests(TestCase):
    def test_a_non_source_is_refused(self) -> None:
        with self.assertRaisesMessage(CommandError, "Not a source we import from"):
            call_command("import_image", "https://example.com/x.jpg")


class StarterListTests(TestCase):
    def test_about_fifty_words_each_with_valid_example_verses(self) -> None:
        words = starter_words()
        self.assertGreaterEqual(len(words), 50)
        self.assertEqual(len({w.word for w in words}), len(words))
        for starter in words:
            self.assertTrue(starter.example_verses, starter.word)
            for verse in starter.example_verses:
                self.assertTrue(parse_reference(verse), f"{starter.word}: {verse}")

    def test_the_mikdash_and_idols_are_marked_sensitive(self) -> None:
        sensitive = {w.word for w in starter_words() if w.sensitive}
        self.assertTrue({"מנורה", "ארון", "כרוב", "תרפים"} <= sensitive)
        self.assertNotIn("גת", sensitive)

    def test_coverage_counts_pictures_that_name_the_word(self) -> None:
        book = make_book()
        use = make_use(make_image(), book, 6, 11, word="הַגַּת")
        make_use(make_image("shoftim-06-2"), book, 6, 12, word="בַּגֵּת")
        del use
        counts = {c.word.word: c.pictures for c in coverage()}
        self.assertEqual(counts["גת"], 2)
        self.assertEqual(counts["גורן"], 0)
