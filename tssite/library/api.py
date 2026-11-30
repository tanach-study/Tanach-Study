"""The public surface of `tssite.library`: the catalog of books, perakim and recordings.

Other packages import from here and nowhere else in `tssite.library`
(import-linter enforces it). The submodules are exposed as namespaces for now;
once the recordings move to the normalized models they become typed functions
that return plain objects instead of ORM rows.
"""

from tssite.legacy.models import Class, TalmudSponsor, TalmudStudy, Teamim
from tssite.library import (
    catalog,
    mishna,
    parasha_plus,
    talmud,
    teachers,
    texts,
    torah,
)
from tssite.library.catalog import schedule_classes
from tssite.library.gematriya import gematriya

__all__ = [
    "Class",
    "TalmudSponsor",
    "TalmudStudy",
    "Teamim",
    "catalog",
    "gematriya",
    "mishna",
    "parasha_plus",
    "schedule_classes",
    "talmud",
    "teachers",
    "texts",
    "torah",
]
