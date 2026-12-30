"""Where Django looks for the app's models.

The models live in the domain packages (`tssite.people`, `tssite.library`,
`tssite.media`, `tssite.schedules`); they are imported here so Django registers them, and so the
old paths the migrations name (`tssite.models.get_class_audio_location`...) keep
working. Application code does not import from here: use the packages' `api`.
"""

from tssite.library.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    PerekSummary,
    Series,
    Sponsor,
    Unit,
)
from tssite.media.models import Recording, TeamimReading
from tssite.people.models import Teacher
from tssite.progress.models import (
    LearningDay,
    RecordingPosition,
    ScheduleFollow,
    UnitCompletion,
)
from tssite.retired import (
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
)
from tssite.schedules.models import Schedule, SchedulePause

__all__ = [
    "Book",
    "BookGroup",
    "Corpus",
    "LearningDay",
    "Part",
    "PerekSummary",
    "Recording",
    "RecordingPosition",
    "Schedule",
    "ScheduleFollow",
    "SchedulePause",
    "Series",
    "Sponsor",
    "Teacher",
    "TeamimReading",
    "Unit",
    "UnitCompletion",
    "get_class_audio_location",
    "get_talmud_audio_location",
    "get_teamim_audio_location",
]
