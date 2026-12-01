"""Builders for the site's public paths.

The Gatsby site's URLs are referenced by the RSS/podcast feeds and by podcast
clients, so every path is built here, in one place, and always ends in a
trailing slash like the Gatsby site's links do.
"""


def with_trailing_slash(path: str) -> str:
    """Return path with exactly one trailing slash (fragments are kept)."""
    if not path or path.endswith("/") or "?" in path or "#" in path:
        return path
    return f"{path}/"


def perek_path(sefer: str, perek: str) -> str:
    return f"/tanach-study/perakim/{sefer}/{perek}/"


def offset_classes_for_parts(length: int, i: int) -> str:
    """Materialize offset classes that center the last, short row of a grid.

    Ported from PartLink.jsx (Mishna/Talmud parts lists).
    """
    diff = length - i
    if 0 < diff < 3:
        if length % 3 == 1 and i == length - 1:
            return "offset-l4 offset-m3" if i % 2 == 0 else "offset-l4"
        if length % 3 == 2 and i == length - 2:
            return "offset-l2 offset-m3" if i % 2 == 0 else "offset-l2"
    return ""


def offset_classes_for_chapters(length: int, i: int) -> str:
    """Like offset_classes_for_parts, with the short lists handled too.

    Ported from ChapterItem.jsx (Yerushalmi page).
    """
    diff = length - i
    if length == 1 and i == 0:
        return "offset-l4 offset-m3"
    if length == 2 and i == 0:
        return "offset-l2"
    if length > 2 and diff < 3:
        if length % 3 == 1 and i == length - 1:
            return "offset-l4 offset-m3" if i % 2 == 0 else "offset-l4"
        if length % 3 == 2 and i == length - 2:
            return "offset-l2 offset-m3" if i % 2 == 0 else "offset-l2"
    return ""
