"""3D models from Sketchfab (spec 45), with two answers saved from the real Data API:
a CC BY-NC Mishkan model (refused) and a CC0 model (accepted). No network."""

import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from tssite.images.api import (
    BadSource,
    Image,
    ImageUse,
    LocalStore,
    NotFree,
    embed_url,
    images_for_perek,
    import_model,
    model_id,
    parse_model,
    parse_model_ref,
)
from tssite.test_images import make_book
from tssite.test_images_import import FakeFetcher
from tssite.testing import make_image, make_use

DATA = Path(__file__).parent / "images" / "test_data"
CC0 = "4fdb2b2cb9e14f12ac7c11f385ce0104"
NC = "41d3c771c13a4cbcbc10353536ffec91"


def fetcher() -> FakeFetcher:
    return FakeFetcher(
        {
            f"https://api.sketchfab.com/v3/models/{CC0}": (
                DATA / "sketchfab_ramesses_cc0.json"
            ).read_bytes(),
            f"https://api.sketchfab.com/v3/models/{NC}": (
                DATA / "sketchfab_tabernacle_by_nc.json"
            ).read_bytes(),
        }
    )


class ParseTests(SimpleTestCase):
    def test_an_address_or_an_id_gives_the_model_id(self) -> None:
        self.assertEqual(parse_model_ref(CC0), CC0)
        for url in (
            f"https://sketchfab.com/3d-models/colossal-sculpture-of-ramesses-ii-{CC0}",
            f"https://sketchfab.com/3d-models/{CC0}",
            f"https://sketchfab.com/models/{CC0}/embed",
            f"https://sketchfab.com/3d-models/x-{CC0}?utm_source=a",
        ):
            with self.subTest(url):
                self.assertEqual(parse_model_ref(url), CC0)

    def test_other_addresses_are_refused(self) -> None:
        for bad in (
            "https://evil.example/3d-models/x-" + CC0,
            "https://sketchfab.com.evil.example/models/" + CC0,
            "https://sketchfab.com/3d-models/short-id",
            "javascript:alert(1)",
            "",
        ):
            with self.subTest(bad), self.assertRaises(BadSource):
                parse_model_ref(bad)

    def test_a_cc0_model_is_read_with_its_credit_and_poster(self) -> None:
        model = parse_model((DATA / "sketchfab_ramesses_cc0.json").read_bytes())
        self.assertEqual(model.uid, CC0)
        self.assertEqual((model.licence, model.licence_name), ("CC0", "CC0 1.0"))
        self.assertEqual(model.author, "danielpett")
        self.assertTrue(model.licence_url.startswith("https://creativecommons.org/"))
        self.assertTrue(model.poster_url.startswith("https://media.sketchfab.com/"))
        self.assertEqual(
            model.page_url,
            f"https://sketchfab.com/3d-models/colossal-sculpture-of-ramesses-ii-{CC0}",
        )

    def test_a_non_commercial_model_is_refused_with_a_reason(self) -> None:
        with self.assertRaises(NotFree) as caught:
            parse_model((DATA / "sketchfab_tabernacle_by_nc.json").read_bytes())
        self.assertIn("NonCommercial", str(caught.exception))
        self.assertIn("D-3", str(caught.exception))

    def test_a_model_with_no_licence_or_a_bad_answer_is_refused(self) -> None:
        with self.assertRaises(NotFree):
            parse_model(b'{"uid": "%s", "license": null}' % CC0.encode())
        with self.assertRaises(BadSource):
            parse_model(b'{"nope": 1}')

    def test_the_embed_address_is_sketchfab_only_and_checks_the_id(self) -> None:
        self.assertEqual(
            embed_url(CC0), f"https://sketchfab.com/models/{CC0}/embed?dnt=1"
        )
        with self.assertRaises(ValueError):
            embed_url('abc"><script>')


class ImportTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.store = LocalStore(Path(self.root.name))

    def test_a_model_is_imported_pending_with_its_poster_and_uses(self) -> None:
        image, created = import_model(
            f"https://sketchfab.com/3d-models/x-{CC0}",
            fetcher(),
            self.store,
            passages=["Judges 6:11"],
        )
        self.assertTrue(created)
        self.assertEqual(image.kind, "3d-still")
        self.assertEqual(image.cdn_key, f"sketchfab:{CC0}")
        self.assertEqual(model_id(image), CC0)
        self.assertEqual(image.review_status, Image.ReviewStatus.PENDING)
        self.assertEqual(image.source_name, "Sketchfab")
        self.assertTrue(self.store.exists(image.thumb_cdn_key))
        use = ImageUse.objects.get()
        self.assertEqual((use.chapter, use.verse_start), (6, 11))
        self.assertEqual(use.status, ImageUse.Status.SUGGESTED)

    def test_importing_again_only_adds_passages(self) -> None:
        import_model(CC0, fetcher(), self.store, passages=["Judges 6:11"])
        again = fetcher()
        _, created = import_model(CC0, again, self.store, passages=["Judges 6:12"])
        self.assertFalse(created)
        self.assertEqual(again.asked, [])
        self.assertEqual(Image.objects.count(), 1)
        self.assertEqual(ImageUse.objects.count(), 2)

    def test_a_refused_model_leaves_nothing_behind(self) -> None:
        with self.assertRaises(NotFree):
            import_model(NC, fetcher(), self.store, passages=["Judges 6:11"])
        self.assertEqual(Image.objects.count(), 0)

    def test_an_unknown_book_is_reported_before_anything_is_fetched(self) -> None:
        asked = fetcher()
        with self.assertRaises(BadSource):
            import_model(CC0, asked, self.store, passages=["Nowhere 1:1"])
        self.assertEqual(asked.asked, [])

    def test_the_command_refuses_a_non_free_model(self) -> None:
        with (
            mock.patch(
                "tssite.management.commands.import_3d.UrlFetcher",
                return_value=fetcher(),
            ),
            self.assertRaisesRegex(CommandError, "Refused"),
        ):
            call_command("import_3d", NC, "--storage-root", self.root.name)


class PerekTests(TestCase):
    def setUp(self) -> None:
        self.book = make_book()
        self.model = make_image(
            "model",
            cdn_key=f"sketchfab:{CC0}",
            kind="3d-still",
            licence="CC0",
            source_url=f"https://sketchfab.com/3d-models/x-{CC0}",
            title_en="A winepress",
        )
        make_use(self.model, self.book, 6, 11)
        make_use(make_image("photo"), self.book, 6, 11)

    def test_3d_models_are_hidden_until_the_flag_is_on(self) -> None:
        self.assertEqual(len(images_for_perek("shofetim", 6)), 1)
        both = images_for_perek("shofetim", 6, three_d=True)
        self.assertEqual(len(both), 2)
        three = next(p for p in both if p.model_id)
        self.assertEqual(
            three.embed_url, f"https://sketchfab.com/models/{CC0}/embed?dnt=1"
        )
        self.assertEqual(three.url, f"https://sketchfab.com/3d-models/x-{CC0}")
        self.assertTrue(three.thumb_url.endswith("/thumbs/model.jpg"))

    def test_a_3d_picture_with_a_bad_key_is_never_shown(self) -> None:
        self.model.cdn_key = "sketchfab:not-an-id"
        self.model.save()
        self.assertEqual(len(images_for_perek("shofetim", 6, three_d=True)), 1)
