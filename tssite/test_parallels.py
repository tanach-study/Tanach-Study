"""Spec 66 (Track E 04): 'Other places in Tanach' and where Chazal quote a pasuk.
Off until D-24 (PARALLELS_ENABLED); the pages never call Sefaria or Dicta."""

import io
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from tssite.library.api import dicta, parallels
from tssite.testing import CDN_STORAGE, make_recording

PAGE = "/tanach-study/perakim/shofetim/6/"


class FakeLinks:
    def chapter_links(
        self, sefer: str, chapter: int
    ) -> dict[int, list[parallels.Place]]:
        return {
            1: [parallels.Place(sefer="shemot", chapter=1, verse=1, source="sefaria")]
        }


class FakeChazal:
    def quotes(self, verses: object) -> dict[int, parallels.ChazalCount]:
        return {
            12: parallels.ChazalCount(
                count=14, top=[parallels.ChazalSource(ref="Berakhot 7a", url="")]
            )
        }


class FakeNakdan:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def add_niqqud(self, text: str) -> str:
        self.calls.append(text)
        return "שָׁלוֹם"


@override_settings(PARALLELS_ENABLED=True, **CDN_STORAGE)
class PageTests(TestCase):
    def setUp(self) -> None:
        make_recording(section="shofetim", section_title="Shofetim", unit="6")

    def test_shofetim_6_shows_parallels_from_the_committed_file(self) -> None:
        with mock.patch("urllib.request.urlopen") as network:
            response = self.client.get(PAGE)
        network.assert_not_called()
        self.assertContains(response, "Other places in Tanach")
        # 6:16 "כי אהיה עמך" and Shemot 3:12, marked in both verses
        self.assertContains(response, "Exodus 3:12")
        self.assertContains(response, "<mark>")
        self.assertContains(response, "I Samuel 9:21")
        self.assertContains(response, 'href="/tanach-study/perakim/shemuel1/9/"')
        self.assertContains(response, "www.sefaria.org/Exodus.3")
        self.assertIn("public", response["Cache-Control"])

    def test_off_shows_nothing(self) -> None:
        with override_settings(PARALLELS_ENABLED=False):
            self.assertNotContains(self.client.get(PAGE), "Other places in Tanach")


class FileTests(SimpleTestCase):
    def test_chazal_counts_and_curated_first(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            book = parallels.BookParallels(
                sefer="shofetim",
                chapters={
                    "6": parallels.ChapterParallels(
                        verses={
                            "16": [
                                parallels.Place(
                                    sefer="shemot",
                                    chapter=3,
                                    verse=12,
                                    shared=["כי אהיה עמך"],
                                ),
                                parallels.Place(
                                    sefer="yirmiyahu",
                                    chapter=1,
                                    verse=8,
                                    source="curated",
                                ),
                            ]
                        },
                        chazal={"12": parallels.ChazalCount(count=14)},
                    )
                },
            )
            parallels.write_book(book, Path(folder))
            found = parallels.parallels_for("shofetim", "6", Path(folder))
        self.assertEqual(found.places[0].source, "curated")
        self.assertIn("<mark>", found.places[1].here_html)
        self.assertIn("<mark>", found.places[1].there_html)
        self.assertEqual(found.chazal[0].count, 14)

    def test_phrase_parallels_from_our_own_text(self) -> None:
        found = parallels.phrase_parallels("shofetim", 6)
        self.assertIn(
            ("shemot", 3, 12), {(p.sefer, p.chapter, p.verse) for p in found[16]}
        )

    def test_sefaria_links_are_parsed(self) -> None:
        answer: dicta.Json = [
            {
                "category": "Tanakh",
                "type": "quotation",
                "anchorRef": "Judges 6:16",
                "ref": "Exodus 3:12",
            },
            {
                "category": "Commentary",
                "anchorRef": "Judges 6:16",
                "ref": "Rashi on Judges 6:16:1",
            },
            {
                "category": "Tanakh",
                "type": "",
                "anchorRef": "Judges 6:15",
                "ref": "I Samuel 9:21-22",
            },
        ]
        found = dicta.parse_sefaria_links(answer, "shofetim", 6)
        self.assertEqual(
            [(p.sefer, p.chapter, p.verse) for p in found[16]], [("shemot", 3, 12)]
        )
        self.assertEqual(
            [(p.sefer, p.chapter, p.verse) for p in found[15]], [("shemuel1", 9, 21)]
        )


class CommandTests(SimpleTestCase):
    def test_generate_keeps_curated_and_adds_fetched_and_chazal(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            parallels.write_book(
                parallels.BookParallels(
                    sefer="shofetim",
                    chapters={
                        "6": parallels.ChapterParallels(
                            verses={
                                "1": [
                                    parallels.Place(
                                        sefer="ruth",
                                        chapter=1,
                                        verse=1,
                                        source="curated",
                                    )
                                ]
                            }
                        )
                    },
                ),
                directory,
            )
            with (
                override_settings(
                    PARALLELS_FETCH_ENABLED=True,
                    DICTA_PARALLELS_URL="https://dicta.example/p",
                ),
                mock.patch(
                    "tssite.management.commands.generate_parallels.link_source",
                    return_value=FakeLinks(),
                ),
                mock.patch(
                    "tssite.management.commands.generate_parallels.chazal_source",
                    return_value=FakeChazal(),
                ),
            ):
                call_command(
                    "generate_parallels",
                    "shofetim",
                    "--chapter",
                    "6",
                    "--fetch-sefaria",
                    "--chazal",
                    "--dir",
                    str(directory),
                    stdout=io.StringIO(),
                )
            data = json.loads((directory / "shofetim.json").read_text())
        verse_1 = data["chapters"]["6"]["verses"]["1"]
        self.assertEqual(
            {p["source"] for p in verse_1}, {"curated", "sefaria", "phrase"}
        )
        self.assertEqual(data["chapters"]["6"]["chazal"]["12"]["count"], 14)

    def test_fetching_and_dicta_need_their_settings(self) -> None:
        with self.assertRaises(CommandError):
            call_command(
                "generate_parallels", "shofetim", "--fetch-sefaria", "--dry-run"
            )
        with self.assertRaises(CommandError):
            call_command("generate_parallels", "shofetim", "--chazal", "--dry-run")

    def test_nakdan_against_a_fake(self) -> None:
        fake = FakeNakdan()
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "summary.txt"
            source.write_text("שלום\n\nשלום\n", encoding="utf-8")
            with (
                override_settings(DICTA_NAKDAN_URL="https://dicta.example/nakdan"),
                mock.patch(
                    "tssite.management.commands.nakdan.nakdan_service",
                    return_value=fake,
                ),
            ):
                call_command("nakdan", str(source), stdout=io.StringIO())
            out = (Path(folder) / "summary.nikud.txt").read_text(encoding="utf-8")
        self.assertEqual(out, "שָׁלוֹם\n\nשָׁלוֹם\n")
        self.assertEqual(fake.calls, ["שלום", "שלום"])

    def test_nakdan_needs_dicta(self) -> None:
        with self.assertRaises(CommandError):
            call_command("nakdan", "/nonexistent")

    def test_the_nakdan_parser(self) -> None:
        answer: dicta.Json = {
            "data": [
                {"str": "שלום", "nakdan": {"options": [{"w": "שָׁל|וֹם"}]}},
                {"str": " ", "sep": True},
                {"str": "עולם", "nakdan": {"options": ["עוֹלָם"]}},
            ]
        }
        with mock.patch("tssite.library.dicta._request", return_value=answer):
            self.assertEqual(
                dicta.DictaNakdan("https://x").add_niqqud("שלום עולם"), "שָׁלוֹם עוֹלָם"
            )
