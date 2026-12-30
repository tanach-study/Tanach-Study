"""Own-pace tracks: starting one, how far it is, marking the next class learned,
and the track on the Today page."""

import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from tssite.library.api import Book
from tssite.progress.api import (
    OwnPaceTrack,
    UnitCompletion,
    mark_learned,
    start_track,
    tracks_for,
)
from tssite.testing import make_recording

SIGNED_IN = {"GOOGLE_LOGIN_ENABLED": True, "ACCOUNTS_HOST": ""}


@override_settings(**SIGNED_IN)
class TrackTests(TestCase):
    def setUp(self) -> None:
        self.user = get_user_model().objects.create_user("dina", "d@example.com")
        self.other = get_user_model().objects.create_user("eli", "e@example.com")
        # Ruth 1 to 4, with perek 2 in two parts
        self.ruth = [
            make_recording(
                division="ketuvim", section="ruth", section_title="Ruth", unit=str(n)
            )
            for n in range(1, 5)
        ]
        make_recording(
            division="ketuvim",
            section="ruth",
            section_title="Ruth",
            unit="2",
            part="b",
        )
        self.book_id = self.ruth[0].part.unit.book_id
        # Berachot dapim 2 to 10, listed out of order
        self.dapim = {
            n: make_recording(
                division="talmud",
                segment="zeraim",
                section="berachot",
                section_title="Berachot",
                unit=str(n),
            )
            for n in (10, 2, 3, 4, 5, 6, 7, 8, 9)
        }
        self.client.force_login(self.user)

    def test_signed_out_is_sent_to_sign_in(self) -> None:
        self.client.logout()
        response = self.client.get("/accounts/tracks/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_start_a_sefer_and_learn_it_in_order(self) -> None:
        response = self.client.post("/accounts/tracks/new/", {"book": self.book_id})
        self.assertRedirects(
            response, "/accounts/tracks/", fetch_redirect_response=False
        )
        [state] = tracks_for(self.user)
        self.assertEqual((state.learned, state.total), (0, 4))
        assert state.next is not None
        self.assertEqual(state.next.label, "Ruth Perek 1")
        self.assertEqual(state.next.url, "/tanach-study/perakim/ruth/1/")

        self.client.post(
            f"/accounts/tracks/{state.id}/learned/", {"next": "/accounts/today/"}
        )
        [state] = tracks_for(self.user)
        self.assertEqual(state.learned, 1)
        assert state.next is not None
        self.assertEqual(state.next.label, "Ruth Perek 2")
        # It is the same progress as "Mark learned" on the perek page
        self.assertEqual(UnitCompletion.objects.filter(user=self.user).count(), 1)

    def test_mark_learned_on_a_perek_page_moves_the_track(self) -> None:
        start_track(self.user, self.book_id, timezone.now())
        later = timezone.now() + datetime.timedelta(seconds=1)
        mark_learned(self.user, self.ruth[2].pk, later.date(), later)
        [state] = tracks_for(self.user)
        self.assertEqual(state.learned, 1)
        assert state.next is not None
        self.assertEqual(state.next.label, "Ruth Perek 1")

    def test_learning_before_the_track_started_does_not_count(self) -> None:
        earlier = timezone.now() - datetime.timedelta(days=30)
        mark_learned(self.user, self.ruth[0].pk, earlier.date(), earlier)
        start_track(self.user, self.book_id, timezone.now())
        [state] = tracks_for(self.user)
        self.assertEqual(state.learned, 0)

    def test_finishing_a_track(self) -> None:
        track = start_track(self.user, self.book_id, timezone.now())
        assert track is not None
        for _ in range(4):
            self.client.post(f"/accounts/tracks/{track.pk}/learned/")
        [state] = tracks_for(self.user)
        self.assertTrue(state.done)
        self.assertIsNone(state.next)
        track.refresh_from_db()
        self.assertIsNotNone(track.finished_at)
        # A finished track leaves the Today page
        self.assertNotContains(self.client.get("/accounts/today/"), "Ruth Perek")

    def test_a_run_of_dapim_in_daf_order(self) -> None:
        book = self.dapim[2].part.unit.book_id
        page = self.client.get(f"/accounts/tracks/new/?book={book}")
        self.assertContains(page, "Berachot Daf 10")
        self.client.post(
            "/accounts/tracks/new/",
            {
                "book": book,
                "first": self.dapim[4].part.unit_id,
                "last": self.dapim[10].part.unit_id,
            },
        )
        [state] = tracks_for(self.user)
        self.assertEqual(state.total, 7)
        assert state.next is not None
        self.assertEqual(state.next.label, "Berachot Daf 4")
        self.assertEqual(state.next.url, "/talmud-study/dapim/zeraim/berachot/4/")
        self.assertEqual(state.title, "Berachot Daf 4 to Daf 10")

    def test_the_today_page_shows_the_next_class(self) -> None:
        start_track(self.user, self.book_id, timezone.now())
        page = self.client.get("/accounts/today/")
        self.assertContains(page, 'Next: <a href="/tanach-study/perakim/ruth/1/">')
        self.assertContains(page, "0 of 4 learned")

    def test_another_learners_track_is_out_of_reach(self) -> None:
        track = start_track(self.other, self.book_id, timezone.now())
        assert track is not None
        self.assertEqual(
            self.client.post(f"/accounts/tracks/{track.pk}/learned/").status_code, 404
        )
        self.assertEqual(
            self.client.post(f"/accounts/tracks/{track.pk}/stop/").status_code, 404
        )
        self.assertEqual(tracks_for(self.user), [])

    def test_stopping_keeps_what_was_learned(self) -> None:
        track = start_track(self.user, self.book_id, timezone.now())
        assert track is not None
        self.client.post(f"/accounts/tracks/{track.pk}/learned/")
        self.client.post(f"/accounts/tracks/{track.pk}/stop/")
        self.assertFalse(OwnPaceTrack.objects.exists())
        self.assertEqual(UnitCompletion.objects.filter(user=self.user).count(), 1)

    def test_an_unknown_book_is_a_404(self) -> None:
        self.assertEqual(
            self.client.get("/accounts/tracks/new/?book=999999").status_code, 404
        )
        self.assertEqual(
            self.client.post("/accounts/tracks/new/", {"book": "x"}).status_code, 404
        )

    def test_the_tracks_page_lists_books_to_pick(self) -> None:
        page = self.client.get("/accounts/tracks/")
        self.assertContains(page, '<optgroup label="Ketuvim">')
        self.assertContains(page, '<optgroup label="Talmud Bavli">')
        self.assertContains(page, "You have no tracks yet.")

    def test_a_masechet_of_mishna_says_it_is_mishna(self) -> None:
        for perek in ("1", "2"):
            for part in ("1", "2"):
                make_recording(
                    division="mishna",
                    segment="zeraim",
                    section="berachot",
                    section_title="Berachot",
                    unit=perek,
                    part=part,
                )
        book = Book.objects.get(slug="berachot", group__corpus_id="mishna")
        start_track(self.user, book.pk, timezone.now())
        [state] = tracks_for(self.user)
        self.assertEqual((state.title, state.total), ("Mishna Berachot", 2))
        assert state.next is not None
        self.assertEqual(state.next.label, "Mishna Berachot Perek 1")
        self.assertEqual(state.next.url, "/mishna-study/perek/zeraim/berachot/1/")
