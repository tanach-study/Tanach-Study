"""The week 6 foundation tables: suggestions, places and the AI-image fields (spec 40)."""

from datetime import date

from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from tssite.images.api import (
    Image,
    ImageSuggestion,
    Place,
    PlaceMention,
)
from tssite.library.api import Book
from tssite.test_images import make_book
from tssite.testing import make_image


class SuggestionTests(TestCase):
    def setUp(self) -> None:
        self.book: Book = make_book()
        self.image = make_image()

    def make(self, method: str = "marble", verse: int = 11) -> ImageSuggestion:
        return ImageSuggestion.objects.create(
            image=self.image, book=self.book, chapter=6, verse=verse, method=method
        )

    def test_a_new_suggestion_is_only_suggested(self) -> None:
        suggestion = self.make()
        self.assertEqual(suggestion.status, "suggested")
        self.assertEqual(suggestion.score, 0)

    def test_one_method_cannot_suggest_the_same_pasuk_twice(self) -> None:
        self.make()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make()
        self.make("acai")  # another method may

    def test_a_suggestion_is_not_a_use_and_shows_nowhere(self) -> None:
        self.make()
        self.assertEqual(self.image.uses.count(), 0)


class PlaceTests(TestCase):
    def setUp(self) -> None:
        self.book: Book = make_book()

    def test_a_place_can_be_mentioned_once_per_pasuk(self) -> None:
        place = Place.objects.create(
            slug="ophrah", name_en="Ophrah", lat=32.5, lon=35.3
        )
        PlaceMention.objects.create(place=place, book=self.book, chapter=6, verse=11)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlaceMention.objects.create(
                place=place, book=self.book, chapter=6, verse=11
            )
        PlaceMention.objects.create(place=place, book=self.book, chapter=6, verse=24)
        self.assertEqual(place.mentions.count(), 2)

    def test_slugs_are_unique_and_a_place_may_have_no_position(self) -> None:
        Place.objects.create(slug="eden", name_en="Eden")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Place.objects.create(slug="eden", name_en="Eden again")
        self.assertIsNone(Place.objects.get(slug="eden").lat)

    def test_deleting_a_picture_keeps_the_place(self) -> None:
        image = make_image()
        place = Place.objects.create(slug="x", name_en="X", image=image)
        image.delete()
        place.refresh_from_db()
        self.assertIsNone(place.image)


class OldCodeTests(TestCase):
    """The previous container does not know the new tables or columns: it must be
    able to keep inserting while the migration runs."""

    def test_rows_with_only_the_old_columns_can_be_inserted(self) -> None:
        book = make_book()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_place (slug, name_en) VALUES ('old', 'Old')"
            )
            cursor.execute(
                "INSERT INTO tssite_image (cdn_key, licence) VALUES ('assets/images/o.jpg', 'PD')"
            )
        image = Image.objects.get(cdn_key="assets/images/o.jpg")
        self.assertEqual(image.review_status, "pending")
        self.assertEqual(image.ai_prompt, "")
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_imagesuggestion (image_id, book_id, chapter, verse, method)"
                " VALUES (%s, %s, 1, 1, 'marble')",
                [image.pk, book.pk],
            )
        self.assertEqual(ImageSuggestion.objects.get().status, "suggested")


class AiImageTests(TestCase):
    def test_an_ai_picture_is_always_sensitive(self) -> None:
        image = Image.objects.create(
            cdn_key="assets/images/ai.png",
            licence="permission",
            kind="ai",
            ai_model="some tool",
            ai_prompt="a threshing floor",
            ai_made_on=date(2026, 11, 20),
        )
        self.assertTrue(image.sensitive)
        image.sensitive = False
        image.save(update_fields=["title_en"])
        image.refresh_from_db()
        self.assertTrue(image.sensitive)
