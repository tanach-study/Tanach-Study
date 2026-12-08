"""Where Django looks for the app's models.

The models live in the domain packages (`tssite.people`, `tssite.library`,
`tssite.media`, `tssite.images`, `tssite.schedules`, `tssite.progress`, `tssite.content`); they are imported here so
Django registers them, and so the old paths the migrations name (`tssite.models.get_class_audio_location`...) keep
working. Application code does not import from here: use the packages' `api`.
"""

from tssite.content.models import (
    BookIntro,
    DailyPost,
    ExternalLink,
    ExternalResource,
    PerekSummary,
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
from tssite.media.dubbing import Dub, TeacherDubConsent
from tssite.media.models import (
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
from tssite.progress.practice_models import (
    Badge,
    ChallengeLevel,
    PendingAudioDeletion,
    ReadingAttempt,
)
from tssite.progress.together import (
    ChildLearned,
    Device,
    GroupMember,
    LearningGroup,
    Siyum,
    WeeklyGoal,
)
from tssite.reminders.models import InboundMessage, OutboundMessage
from tssite.retired import (
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
)
from tssite.schedules.models import Schedule, ScheduleFollow, SchedulePause

__all__ = [
    "Badge",
    "Book",
    "BookGroup",
    "BookIntro",
    "ChallengeLevel",
    "ChildLearned",
    "Corpus",
    "DailyPost",
    "Device",
    "Dub",
    "ExternalLink",
    "ExternalResource",
    "GroupMember",
    "Image",
    "ImageSuggestion",
    "ImageUse",
    "InboundMessage",
    "LearnerSettings",
    "LearningDay",
    "LearningGroup",
    "MediaStatus",
    "OutboundMessage",
    "Part",
    "PendingAudioDeletion",
    "PerekSummary",
    "Place",
    "PlaceMention",
    "ReadingAttempt",
    "Recording",
    "RecordingPosition",
    "Schedule",
    "ScheduleFollow",
    "SchedulePause",
    "Series",
    "Siyum",
    "Sponsor",
    "Teacher",
    "TeacherDubConsent",
    "TeamimReading",
    "Unit",
    "UnitCompletion",
    "Video",
    "VideoLink",
    "WeeklyGoal",
    "get_class_audio_location",
    "get_talmud_audio_location",
    "get_teamim_audio_location",
]
