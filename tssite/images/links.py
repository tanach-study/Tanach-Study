"""Picture sources we cannot copy (spec 42, J41e): shown as credited links under the
See it panel ("More pictures elsewhere"). Nothing from them is stored or embedded.
BiblePlaces, the IAA and the Israel Museum stay link-only unless permission or a
purchase is arranged (D-3).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PictureSource:
    key: str
    name: str
    url: str
    note: str
    paid: bool = False


PICTURE_SOURCES: tuple[PictureSource, ...] = (
    PictureSource(
        "bibleplaces",
        "BiblePlaces Photo Companion to the Bible",
        "https://www.bibleplaces.com/photo-companion-to-the-bible/",
        "Photographs organized by verse.",
        paid=True,
    ),
    PictureSource(
        "iaa",
        "Israel Antiquities Authority",
        "https://www.iaa.org.il/",
        "The national collection database and archive.",
    ),
    PictureSource(
        "israel-museum",
        "The Israel Museum",
        "https://www.imj.org.il/en/collections",
        "Objects from the collections, online.",
    ),
    PictureSource(
        "biblewalks",
        "BibleWalks",
        "https://www.biblewalks.com/",
        "Sites and photographs of the places in the text.",
    ),
    PictureSource(
        "bas",
        "Biblical Archaeology Society",
        "https://www.biblicalarchaeology.org/",
        "Articles and images from the archaeology of the Bible.",
    ),
    PictureSource(
        "google-arts",
        "Google Arts & Culture",
        "https://artsandculture.google.com/",
        "Museum collections and virtual visits.",
    ),
)
