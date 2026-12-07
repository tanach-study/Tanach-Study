"""What a learner's personal schedule can walk through.

A track is a list of corpora (and optionally one sefer of them); its steps are
the perakim, in Tanach order, from `tssite.catalog.api.track_units`. The keys
are stored on `Schedule.track`, so they must not change once used: "nach",
"neviim", "ketuvim", "tehillim", and "sefer:<slug>" for any one sefer of Nach.
"""

from dataclasses import dataclass

from tssite.catalog.api import TrackUnit, catalog, track_units

NACH = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")
SEFER_PREFIX = "sefer:"


@dataclass(frozen=True)
class Track:
    key: str
    name: str
    hebrew: str
    description: str
    divisions: tuple[str, ...]
    book: str | None = None

    def units(self) -> list[TrackUnit]:
        return track_units(self.divisions, self.book)


TRACKS: tuple[Track, ...] = (
    Track(
        "nach",
        "All of Nach",
        "נביאים וכתובים",
        "Every perek of Neviim and Ketuvim, in the order Tanach Study teaches them.",
        NACH,
    ),
    Track(
        "neviim",
        "Neviim",
        "נביאים",
        "From Yehoshua through Trei Asar.",
        ("neviim_rishonim", "neviim_aharonim", "tere_assar"),
    ),
    Track(
        "ketuvim",
        "Ketuvim",
        "כתובים",
        "Every perek of Ketuvim, in the order Tanach Study teaches them.",
        ("ketuvim",),
    ),
    Track(
        "tehillim",
        "Tehillim",
        "תהלים",
        "All 150 perakim of Tehillim.",
        ("ketuvim",),
        "tehillim",
    ),
)

_BY_KEY = {track.key: track for track in TRACKS}


def sefarim() -> list[tuple[str, str]]:
    """(slug, title) of every sefer of Nach that has classes, in order."""
    return [
        (slug, title or slug.replace("_", " ").title())
        for slug, title in catalog.nach_sefer_titles()
    ]


def get_track(key: str) -> Track | None:
    """The track stored as `key`, or None if there is no such track."""
    track = _BY_KEY.get(key)
    if track is not None:
        return track
    if key.startswith(SEFER_PREFIX):
        slug = key.removeprefix(SEFER_PREFIX)
        for sefer, title in sefarim():
            if sefer == slug:
                return Track(key, title, "", f"Every perek of {title}.", NACH, slug)
    return None
