"""Where Django looks for the app's models.

The models live in the domain packages (`tssite.people`, `tssite.library`,
`tssite.media`, `tssite.images`, `tssite.schedules`, `tssite.progress`, `tssite.content`); they are imported here so
Django registers them, and so the old paths the migrations name (`tssite.models.get_class_audio_location`...) keep
working. Application code does not import from here: use the packages' `api`.
"""

from tssite.content.models import (
    BookIntro,
    DailyPost,
    Dedication,
    ExternalLink,
    ExternalResource,
    Insight,
    LearningShare,
    PasukReference,
    PerekSummary,
    ReaderItem,
    ReaderSource,
    ReaderWeek,
    StructureOverlay,
)
from tssite.images.models import Image, ImageSuggestion, ImageUse, Place, PlaceMention
from tssite.library.models import (
    Book,
    BookGroup,
    Corpus,
    Part,
    Series,
    Sponsor,
    Unit,
)
from tssite.media.models import (
    DailyStat,
    MediaStatus,
    Recording,
    TeamimReading,
    Video,
    VideoLink,
)
from tssite.people.models import Teacher
from tssite.progress.models import (
    ContinuousPlayback,
    LearnerSettings,
    LearningDay,
    RecordingPosition,
    UnitCompletion,
)
from tssite.reminders.models import (
    InboundMessage,
    OutboundMessage,
    ReaderSubscription,
)
from tssite.retired import (
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
)
from tssite.schedules.models import Schedule, ScheduleFollow, SchedulePause

__all__ = [
    "Book",
    "BookGroup",
    "BookIntro",
    "Corpus",
    "DailyPost",
    "DailyStat",
    "Dedication",
    "ExternalLink",
    "ExternalResource",
    "Image",
    "ImageSuggestion",
    "ImageUse",
    "InboundMessage",
    "Insight",
    "LearnerSettings",
    "LearningDay",
    "LearningShare",
    "MediaStatus",
    "OutboundMessage",
    "Part",
    "PasukReference",
    "PerekSummary",
    "Place",
    "PlaceMention",
    "ReaderItem",
    "ReaderSource",
    "ReaderSubscription",
    "ReaderWeek",
    "Recording",
    "RecordingPosition",
    "Schedule",
    "ScheduleFollow",
    "SchedulePause",
    "Series",
    "Sponsor",
    "StructureOverlay",
    "Teacher",
    "TeamimReading",
    "Unit",
    "UnitCompletion",
    "Video",
    "VideoLink",
    "get_class_audio_location",
    "get_talmud_audio_location",
    "get_teamim_audio_location",
]
