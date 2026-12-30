import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from pydantic import ValidationError

from tssite.media.api import (
    PlaylistMap,
    Track,
    parse_playlist_map,
    place_video,
    playlist_map,
    playlist_memberships_from_lines,
    sort_videos,
    track_in_library,
)
from tssite.testing import make_recording

MISHNA_DATA = Path(__file__).resolve().parent / "library" / "data" / "mishna"
PARASHA_PLUS_GROUPS = {
    "analysis",
    "archaeology",
    "haftara",
    "harambam",
    "midrash",
    "missvot",
    "ramban",
    "rashi",
}

SHABBAT = Track("mishna", "moed", "shabbat", teacher="Jesse Salem")
RASHI = Track("parasha", "rashi", teacher="Rabbi Albert Setton")
GUESS = Track("parasha", "analysis", teacher="Rabbi Nathan Dweck")

FIXTURE = {
    "channel_id": "UCexample",
    "checked": "2026-12-30",
    "playlists": [
        {
            "playlist_id": "PLshabbat",
            "title": "Masechet Shabbat - Jesse Salem",
            "status": "mapped",
            "corpus": "mishna",
            "group": "moed",
            "book": "shabbat",
            "teacher": "Jesse Salem",
        },
        {
            "playlist_id": "PLrashi",
            "title": "Rashi in Parasha - Rabbi Albert Setton",
            "status": "mapped",
            "corpus": "parasha",
            "group": "rashi",
            "teacher": "Rabbi Albert Setton",
        },
        {
            "playlist_id": "PLibnezra",
            "title": "Ibn Ezra in Parasha - Rabbi Nathan Dweck",
            "status": "proposed",
            "corpus": "parasha",
            "group": "analysis",
            "teacher": "Rabbi Nathan Dweck",
        },
        {"playlist_id": "PLevent", "title": "Siyum", "status": "skip"},
    ],
}


def fixture(**changes: object) -> PlaylistMap:
    return parse_playlist_map(json.dumps({**FIXTURE, **changes}))


class MappingFileTests(SimpleTestCase):
    def test_real_file_parses_and_covers_the_channel(self) -> None:
        mapping = playlist_map()
        self.assertEqual(mapping.channel_id, "UC0b52aDc7f8VTtxT-Ktfb6Q")
        self.assertEqual(len(mapping.playlists), 62)

    def test_real_mishna_books_exist_in_the_text(self) -> None:
        for entry in playlist_map().playlists:
            if entry.corpus != "mishna":
                continue
            seder = json.loads((MISHNA_DATA / f"{entry.group}.json").read_text())
            self.assertIn(entry.book, seder, entry.title)

    def test_real_parasha_plus_groups_are_known_tracks(self) -> None:
        for entry in playlist_map().playlists:
            if entry.corpus == "parasha":
                self.assertIn(entry.group, PARASHA_PLUS_GROUPS, entry.title)

    def test_rejects_bad_entries(self) -> None:
        bad: list[dict[str, str]] = [
            {"playlist_id": "PLx", "title": "x", "status": "mapped", "corpus": "nope"},
            {"playlist_id": "PLx", "title": "x", "status": "skip", "corpus": "mishna"},
            {
                "playlist_id": "PLx",
                "title": "x",
                "status": "mapped",
                "corpus": "mishna",
                "book": "shabbat",
            },
            {"playlist_id": "nope", "title": "x", "status": "skip"},
            {"playlist_id": "PLx", "title": "x", "status": "skip", "extra": "y"},
        ]
        for entry in bad:
            with self.subTest(entry=entry), self.assertRaises(ValidationError):
                fixture(playlists=[entry])
        with self.assertRaises(ValidationError):
            fixture(playlists=[FIXTURE["playlists"][0]] * 2)
        for part_of in ("PLmissing", "PLx"):
            with self.subTest(part_of=part_of), self.assertRaises(ValidationError):
                fixture(
                    playlists=[
                        {
                            "playlist_id": "PLx",
                            "title": "x",
                            "status": "skip",
                            "part_of": part_of,
                        }
                    ]
                )


class PlaceVideoTests(SimpleTestCase):
    def setUp(self) -> None:
        self.mapping = fixture()

    def place(self, *playlists: str) -> tuple[str, Track | None]:
        p = place_video("abcdefghijk", playlists, self.mapping)
        return p.outcome, p.track

    def test_mapped_playlist_sorts(self) -> None:
        self.assertEqual(self.place("PLshabbat"), ("sorted", SHABBAT))

    def test_mapped_outranks_event_and_unknown(self) -> None:
        self.assertEqual(
            self.place("PLevent", "PLnew", "PLshabbat"), ("sorted", SHABBAT)
        )

    def test_mapped_outranks_proposed(self) -> None:
        self.assertEqual(self.place("PLibnezra", "PLrashi"), ("sorted", RASHI))

    def test_proposed_only(self) -> None:
        self.assertEqual(self.place("PLibnezra"), ("proposed", GUESS))

    def test_two_tracks_conflict(self) -> None:
        p = place_video("abcdefghijk", ["PLshabbat", "PLrashi"], self.mapping)
        self.assertEqual(p.outcome, "conflict")
        self.assertIsNone(p.track)
        self.assertEqual(set(p.candidates), {SHABBAT, RASHI})

    def test_unknown_playlist_is_unmapped(self) -> None:
        p = place_video("abcdefghijk", ["PLevent", "PLnew"], self.mapping)
        self.assertEqual(p.outcome, "unmapped")
        self.assertEqual(p.unmapped, ("PLnew",))

    def test_events_only_and_no_playlist(self) -> None:
        self.assertEqual(self.place("PLevent"), ("skipped", None))
        self.assertEqual(self.place(), ("no-playlist", None))

    def test_section_playlist_outranks_its_parent(self) -> None:
        helek = {
            "playlist_id": "PLhelek",
            "title": "Introduction to Perek Helek",
            "status": "mapped",
            "corpus": "mishna",
            "group": "introduction",
            "book": "perek-helek",
            "part_of": "PLshabbat",
        }
        playlists = [*FIXTURE["playlists"], helek]
        mapping = fixture(playlists=playlists)
        p = place_video("abcdefghijk", ["PLshabbat", "PLhelek"], mapping)
        self.assertEqual(p.outcome, "sorted")
        self.assertEqual(p.track, Track("mishna", "introduction", "perek-helek"))
        p = place_video("abcdefghijk", ["PLshabbat"], mapping)
        self.assertEqual(p.track, SHABBAT)

    def test_track_key(self) -> None:
        self.assertEqual(SHABBAT.key, "mishna/moed/shabbat~Jesse Salem")
        self.assertEqual(
            Track("mishna", "moed", series="second").key, "mishna/moed@second"
        )


class MembershipTests(SimpleTestCase):
    def test_reads_yt_dlp_lines_and_pairs(self) -> None:
        lines = [
            json.dumps({"id": "aaaaaaaaaaa", "playlist_id": "PLshabbat"}),
            json.dumps(
                {
                    "url": "https://www.youtube.com/watch?v=bbbbbbbbbbb",
                    "playlist_id": "PLrashi",
                }
            ),
            "PLrashi https://youtu.be/aaaaaaaaaaa",
            "PLrashi aaaaaaaaaaa",  # repeated: counted once
            json.dumps({"id": "ccccccccccc"}),  # no playlist
            "{not json",
            "too many words here",
            "",
        ]
        self.assertEqual(
            playlist_memberships_from_lines(lines),
            {"aaaaaaaaaaa": ["PLshabbat", "PLrashi"], "bbbbbbbbbbb": ["PLrashi"]},
        )

    def test_sort_with_channel_list(self) -> None:
        placements = sort_videos(
            {"aaaaaaaaaaa": ["PLshabbat"]}, fixture(), ["aaaaaaaaaaa", "zzzzzzzzzzz"]
        )
        self.assertEqual([p.outcome for p in placements], ["sorted", "no-playlist"])


class LibraryTests(TestCase):
    def test_track_in_library(self) -> None:
        make_recording(division="mishna", segment="moed", section="shabbat")
        self.assertTrue(track_in_library(SHABBAT))
        self.assertTrue(track_in_library(Track("mishna", "moed")))
        self.assertFalse(track_in_library(Track("mishna", "moed", "yoma")))
        self.assertFalse(track_in_library(RASHI))


class CommandTests(TestCase):
    def test_summary_and_csv(self) -> None:
        make_recording(division="mishna", segment="moed", section="shabbat")
        real = playlist_map().playlists
        shabbat = next(e.playlist_id for e in real if e.book == "shabbat")
        event = next(e.playlist_id for e in real if e.status == "skip")
        with TemporaryDirectory() as tmp:
            lists = Path(tmp) / "playlists.jsonl"
            lists.write_text(
                "\n".join(
                    [
                        json.dumps({"id": "aaaaaaaaaaa", "playlist_id": shabbat}),
                        json.dumps({"id": "bbbbbbbbbbb", "playlist_id": event}),
                        json.dumps({"id": "ccccccccccc", "playlist_id": "PLbrandnew"}),
                    ]
                )
            )
            channel = Path(tmp) / "channel.txt"
            channel.write_text("aaaaaaaaaaa\nbbbbbbbbbbb\nccccccccccc\nddddddddddd\n")
            out = StringIO()
            call_command(
                "sort_videos",
                playlist_videos=str(lists),
                channel_videos=str(channel),
                check_library=True,
                stdout=out,
            )
            text = out.getvalue()
            self.assertIn("sorted                             1", text)
            self.assertIn("in no playlist                     1", text)
            self.assertIn("PLbrandnew", text)
            self.assertIn("mishna/moed/shabbat~Jesse Salem", text)

            out = StringIO()
            call_command(
                "sort_videos",
                playlist_videos=str(lists),
                check_library=True,
                output="csv",
                stdout=out,
            )
            rows = out.getvalue().splitlines()
            self.assertEqual(
                rows[0], "video_id,outcome,track,playlists,candidates,in_library"
            )
            self.assertTrue(
                rows[1].startswith("aaaaaaaaaaa,sorted,mishna/moed/shabbat")
            )
            self.assertTrue(rows[1].endswith(",yes"))
            self.assertEqual(len(rows), 4)
