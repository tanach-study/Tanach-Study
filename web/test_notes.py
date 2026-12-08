"""Spec 56 (Track D, N12): notes and highlights on the perek text, My notes, and
printing them. Off until NOTES_ENABLED; printing also needs the print center
(D-17)."""

import json

from django.db import connection
from django.test import TestCase, override_settings

from tssite.library.api import mam, texts
from tssite.progress.api import (
    Highlight,
    HighlightView,
    Note,
    Passage,
    book_for,
    hebrew_words,
    marked_words,
    save_highlight,
    save_note,
)
from tssite.testing import CDN_STORAGE, GOOGLE_ON, make_learner, make_recording

ON = override_settings(NOTES_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE)
PEREK = "/tanach-study/perakim/shofetim/6/"
NOTES = "/accounts/notes/"


def post(client: object, url: str, body: dict[str, object]) -> object:
    return client.post(url, json.dumps(body), content_type="application/json")  # type: ignore[attr-defined]  # a test Client


class OffByDefaultTests(TestCase):
    def test_every_address_is_a_404_and_the_page_loads_no_script(self) -> None:
        make_recording(section="shofetim", unit="6")
        user = make_learner()
        self.client.force_login(user)
        with override_settings(**GOOGLE_ON, PRINT_CENTER_ENABLED=True):
            for url in (
                f"{NOTES}?book=shofetim&chapter=6",
                "/accounts/notes/all/",
                "/accounts/print/notes/shofetim/6/",
            ):
                self.assertEqual(self.client.get(url).status_code, 404, url)
            self.assertEqual(
                self.client.post("/accounts/notes/1/delete/").status_code, 404
            )
            page = self.client.get(PEREK)
        self.assertNotContains(page, "notes.js")
        self.assertNotContains(page, "data-notes")
        self.assertNotContains(page, 'id="v1"')


class ModelTests(TestCase):
    def test_old_code_can_insert_with_only_the_required_columns(self) -> None:
        book = make_recording(section="shofetim", unit="6").part.unit.book
        user = make_learner()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO tssite_note (user_id, book_id, chapter, verse_start, verse_end)"
                " VALUES (%s, %s, 6, 11, 11)",
                [user.pk, book.pk],
            )
            cursor.execute(
                "INSERT INTO tssite_highlight (user_id, book_id, chapter, verse)"
                " VALUES (%s, %s, 6, 11)",
                [user.pk, book.pk],
            )
        note = Note.objects.get()
        self.assertEqual(note.body, "")
        self.assertIsNotNone(note.created_at)
        self.assertEqual(Highlight.objects.get().colour, "yellow")

    def test_deleting_the_user_deletes_their_notes_and_highlights(self) -> None:
        book = make_recording(section="shofetim", unit="6").part.unit.book
        user = make_learner()
        other = make_learner("leah")
        passage = Passage(6, 11, 11, 0, 2)
        save_note(user, book, passage, "hiding from Midian")
        save_highlight(user, book, passage, "green")
        save_note(other, book, passage, "theirs")
        user.delete()
        self.assertEqual(Note.objects.count(), 1)
        self.assertEqual(Highlight.objects.count(), 0)

    def test_the_book_is_found_by_its_slug_nach_first(self) -> None:
        nach = make_recording(section="shofetim", unit="6").part.unit.book
        make_recording(division="parasha", section="shofetim", unit="1")
        self.assertEqual(book_for("shofetim"), nach)
        self.assertIsNone(book_for("nothing"))


class WordTests(TestCase):
    def test_a_paseq_is_not_a_word_and_takes_the_colour_before_it(self) -> None:
        text = "וַיֹּאמֶר ׀ אֵלָיו גִּדְעוֹן"
        self.assertEqual(len(hebrew_words(text)), 3)
        marks = [HighlightView(1, 6, 1, 0, 0, "pink")]
        self.assertEqual(
            marked_words(text, marks),
            [("וַיֹּאמֶר", "pink"), ("׀", "pink"), ("אֵלָיו", ""), ("גִּדְעוֹן", "")],
        )

    def test_a_whole_verse_highlight_marks_every_word(self) -> None:
        marks = [HighlightView(1, 6, 1, None, None, "blue")]
        self.assertTrue(all(c == "blue" for _, c in marked_words("א ב ג", marks)))

    def test_a_bad_passage_is_refused(self) -> None:
        self.assertFalse(Passage(6, 12, 11).valid())
        self.assertFalse(Passage(6, 11, 11, 3, None).valid())
        self.assertFalse(Passage(6, 11, 11, 4, 2).valid())
        self.assertTrue(Passage(6, 10, 11, 4, 2).valid())


@ON
class NotesApiTests(TestCase):
    def setUp(self) -> None:
        self.recording = make_recording(section="shofetim", unit="6")
        self.user = make_learner()
        self.client.force_login(self.user)

    def test_signed_out_gets_a_401(self) -> None:
        self.client.logout()
        response = self.client.get(f"{NOTES}?book=shofetim&chapter=6")
        self.assertEqual(response.status_code, 401)

    def test_create_edit_delete_a_note_and_it_comes_back_on_reload(self) -> None:
        body = {
            "book": "shofetim",
            "chapter": 6,
            "verse_start": 11,
            "verse_end": 11,
            "word_start": 6,
            "word_end": 8,
            "body": "hiding from Midian",
        }
        created = post(self.client, NOTES, body).json()  # type: ignore[attr-defined]  # a test response
        self.assertEqual(created["body"], "hiding from Midian")
        listed = self.client.get(f"{NOTES}?book=shofetim&chapter=6").json()
        self.assertEqual([n["id"] for n in listed["notes"]], [created["id"]])
        changed = post(
            self.client, NOTES, {**body, "id": created["id"], "body": "גדעון"}
        ).json()  # type: ignore[attr-defined]  # a test response
        self.assertEqual(changed["body"], "גדעון")
        self.assertEqual(Note.objects.count(), 1)
        gone = self.client.post(f"/accounts/notes/{created['id']}/delete/")
        self.assertEqual(gone.status_code, 200)
        self.assertEqual(Note.objects.count(), 0)

    def test_selecting_across_verses_10_to_11_stores_the_range(self) -> None:
        body = {
            "book": "shofetim",
            "chapter": 6,
            "verse_start": 10,
            "verse_end": 11,
            "word_start": 4,
            "word_end": 2,
            "body": "",
        }
        note = post(self.client, NOTES, body).json()  # type: ignore[attr-defined]  # a test response
        self.assertEqual((note["verse_start"], note["verse_end"]), (10, 11))
        self.assertEqual((note["word_start"], note["word_end"]), (4, 2))
        del body["body"]
        marks = post(
            self.client, "/accounts/notes/highlights/", {**body, "colour": "green"}
        ).json()  # type: ignore[attr-defined]  # a test response
        rows = [
            (h["verse"], h["word_start"], h["word_end"]) for h in marks["highlights"]
        ]
        self.assertEqual(rows, [(10, 4, 999), (11, 0, 2)])

    def test_a_note_can_pin_a_moment_in_the_class(self) -> None:
        body = {
            "book": "shofetim",
            "chapter": 6,
            "verse_start": 11,
            "verse_end": 11,
            "body": "explained here",
            "recording": self.recording.pk,
            "at_ms": 760_000,
        }
        note = post(self.client, NOTES, body).json()  # type: ignore[attr-defined]  # a test response
        self.assertEqual(
            (note["recording"], note["at_ms"]), (self.recording.pk, 760_000)
        )
        page = self.client.get("/accounts/notes/all/")
        self.assertContains(page, f"?recording={self.recording.pk}&amp;at=760#listen")
        self.assertContains(page, "Play from 12:40")

    def test_another_learner_never_sees_or_changes_them(self) -> None:
        book = book_for("shofetim")
        assert book is not None
        mine = save_note(self.user, book, Passage(6, 11, 11), "mine")
        assert mine is not None
        save_highlight(self.user, book, Passage(6, 11, 11), "pink")
        other = make_learner("leah")
        self.client.force_login(other)
        listed = self.client.get(f"{NOTES}?book=shofetim&chapter=6").json()
        self.assertEqual(listed, {"notes": [], "highlights": []})
        body = {"book": "shofetim", "chapter": 6, "verse_start": 1, "verse_end": 1}
        refused = post(self.client, NOTES, {**body, "id": mine.id, "body": "x"})
        self.assertEqual(refused.status_code, 400)  # type: ignore[attr-defined]  # a test response
        self.assertEqual(
            self.client.post(f"/accounts/notes/{mine.id}/delete/").status_code, 404
        )
        self.assertEqual(Note.objects.get().body, "mine")
        self.assertNotContains(self.client.get("/accounts/notes/all/"), "mine")

    def test_bad_input_is_refused(self) -> None:
        base = {"book": "shofetim", "chapter": 6, "verse_start": 11, "verse_end": 11}
        for body in (
            {**base, "verse_end": 10},
            {**base, "colour": "red"},
            {**base, "body": "x" * 5001},
            {**base, "extra": 1},
        ):
            self.assertEqual(post(self.client, NOTES, body).status_code, 400, body)  # type: ignore[attr-defined]  # a test response
        self.assertEqual(
            post(self.client, NOTES, {**base, "book": "nothing"}).status_code,  # type: ignore[attr-defined]  # a test response
            404,
        )
        self.assertEqual(
            post(
                self.client, "/accounts/notes/highlights/", {**base, "colour": "red"}
            ).status_code,  # type: ignore[attr-defined]  # a test response
            400,
        )

    def test_the_perek_page_loads_the_script_and_stays_the_same_for_everyone(
        self,
    ) -> None:
        signed_in = self.client.get(PEREK)
        self.client.logout()
        visitor = self.client.get(PEREK)
        for page in (signed_in, visitor):
            self.assertContains(page, "web/js/notes.js")
            self.assertContains(
                page, 'data-notes-sefer="shofetim" data-notes-chapter="6"'
            )
            self.assertContains(page, 'id="v11"')
        self.assertEqual(signed_in.content, visitor.content)


@ON
class MyNotesPageTests(TestCase):
    def test_notes_are_listed_by_sefer_in_tanach_order(self) -> None:
        user = make_learner()
        shofetim = make_recording(
            section="shofetim", section_title="Shofetim", unit="6"
        ).part.unit.book
        yehoshua = make_recording(section="yehoshua", unit="1").part.unit.book
        shofetim.sequence, yehoshua.sequence = 7, 6
        shofetim.save()
        yehoshua.save()
        save_note(user, shofetim, Passage(6, 11, 11), "Gideon")
        save_note(user, yehoshua, Passage(1, 8, 8), "")
        self.client.force_login(user)
        page = self.client.get("/accounts/notes/all/").content.decode()
        self.assertLess(page.index("Yehoshua 1:8"), page.index("Shofetim 6:11"))
        self.assertIn("Bookmark", page)
        self.assertNotIn("/accounts/print/notes/", page)
        with override_settings(PRINT_CENTER_ENABLED=True):
            printed = self.client.get("/accounts/notes/all/")
        self.assertContains(printed, 'href="/accounts/print/notes/shofetim/6/"')

    def test_my_learning_links_to_my_notes(self) -> None:
        self.client.force_login(make_learner())
        self.assertContains(self.client.get("/accounts/me/"), "/accounts/notes/all/")


@override_settings(
    PRINT_CENTER_ENABLED=True, NOTES_ENABLED=True, **GOOGLE_ON, **CDN_STORAGE
)
class PrintMyNotesTests(TestCase):
    def setUp(self) -> None:
        self.book = make_recording(section="shofetim", unit="6").part.unit.book
        self.user = make_learner()
        self.client.force_login(self.user)

    def test_it_prints_the_notes_and_highlights_and_changes_the_name(self) -> None:
        save_note(self.user, self.book, Passage(6, 11, 11, 6, 8), "hiding from Midian")
        save_highlight(self.user, self.book, Passage(6, 11, 11, 0, 1), "yellow")
        page = self.client.get("/accounts/print/notes/shofetim/6/")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "hiding from Midian")
        self.assertContains(page, '<mark class="hl hl-yellow">', count=2)
        # שמות הקודש: the Name is changed in the Tanach text
        self.assertContains(page, "ה׳")
        self.assertNotContains(page, "יְהוָה")
        self.assertNotContains(page, "יְהֹוָה")

    def test_the_learners_own_words_print_as_written(self) -> None:
        save_note(self.user, self.book, Passage(6, 12, 12), "יְהוָה עִמְּךָ")
        self.assertContains(
            self.client.get("/accounts/print/notes/shofetim/6/"), "יְהוָה עִמְּךָ"
        )

    def test_off_with_the_print_center_and_for_visitors(self) -> None:
        with override_settings(PRINT_CENTER_ENABLED=False):
            self.assertEqual(
                self.client.get("/accounts/print/notes/shofetim/6/").status_code, 404
            )
        self.assertEqual(
            self.client.get("/accounts/print/notes/shofetim/x/").status_code, 404
        )
        self.client.logout()
        self.assertEqual(
            self.client.get("/accounts/print/notes/shofetim/6/").status_code, 302
        )

    def test_print_marks_the_words_of_the_text_the_screen_shows(self) -> None:
        # Verse 5 has a ketiv and qere in the plain text (יבאו [וּבָאוּ]) but one word
        # on the screen: print uses the screen's text so the word indexes agree
        screen = texts.teamim_chapter("shofetim", "6")
        assert screen is not None
        words = hebrew_words(screen[0][4])
        save_highlight(self.user, self.book, Passage(6, 5, 5, 5, 5), "blue")
        page = self.client.get("/accounts/print/notes/shofetim/6/").content.decode()
        marked = page.split('<mark class="hl hl-blue">')[1].split("</mark>")[0]
        self.assertEqual(marked, mam.strip_teamim(words[5]))
        self.assertNotIn("[וּבָאוּ]", page)
