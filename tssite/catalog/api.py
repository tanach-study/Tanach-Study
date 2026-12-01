"""The public surface of `tssite.catalog`: what the pages and feeds ask of the catalog.

Other packages import from here and nowhere else in `tssite.catalog`
(import-linter enforces it). The submodules are exposed as namespaces for now;
once the recordings move to the normalized models they become typed functions
that return plain objects instead of ORM rows.
"""

from tssite.catalog import (
    catalog,
    mishna,
    parasha_plus,
    talmud,
    teachers,
    torah,
)
from tssite.catalog.catalog import schedule_classes
from tssite.legacy.models import Class, TalmudSponsor, TalmudStudy, Teamim

__all__ = [
    "Class",
    "TalmudSponsor",
    "TalmudStudy",
    "Teamim",
    "catalog",
    "mishna",
    "parasha_plus",
    "schedule_classes",
    "talmud",
    "teachers",
    "torah",
]
