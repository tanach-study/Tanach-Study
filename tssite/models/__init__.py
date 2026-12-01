"""Where Django looks for the app's models.

The models live in the domain packages (`tssite.people`, `tssite.legacy`,
`tssite.schedules`); they are imported here so Django registers them, and so the
old paths the migrations name (`tssite.models.get_class_audio_location`...) keep
working. Application code does not import from here: use the packages' `api`.
"""

from tssite.legacy.models import (
    Class,
    ShasSedarim,
    TalmudSponsor,
    TalmudStudy,
    Teamim,
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
    masechetot_by_seder,
)
from tssite.library.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    Series,
    Sponsor,
    Unit,
)
from tssite.media.models import Recording, TeamimReading
from tssite.people.models import Teacher
from tssite.schedules.models import Schedule, SchedulePause

__all__ = [
    "Book",
    "BookGroup",
    "Class",
    "Corpus",
    "Part",
    "Recording",
    "Schedule",
    "SchedulePause",
    "Series",
    "ShasSedarim",
    "Sponsor",
    "TalmudSponsor",
    "TalmudStudy",
    "Teacher",
    "Teamim",
    "TeamimReading",
    "Unit",
    "get_class_audio_location",
    "get_talmud_audio_location",
    "get_teamim_audio_location",
    "masechetot_by_seder",
]
