"""Where Django looks for the app's models.

The models live in the domain packages (`tssite.people`, `tssite.library`,
`tssite.media`, `tssite.images`, `tssite.transcripts`, `tssite.schedules`, `tssite.progress`, `tssite.content`,
`tssite.ask`); they are imported here so
Django registers them, and so the old paths the migrations name (`tssite.models.get_class_audio_location`...) keep
working. Application code does not import from here: use the packages' `api`.
"""

from tssite.ask.models import Answer, Question, TeacherQuestion, TranscriptChunk
from tssite.content.models import (
    BookIntro,
    DailyPost,
    DiscussionPrompt,
    ExternalLink,
    ExternalResource,
    Flashcard,
    PerekSummary,
    Quiz,
    QuizQuestion,
    Recap,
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
    MediaStatus,
    Recording,
    TeamimReading,
    Video,
    VideoLink,
)
from tssite.people.models import Teacher
from tssite.progress.models import (
    ContinuousPlayback,
    Highlight,
    LearnerSettings,
    LearningDay,
    Playlist,
    PlaylistItem,
    Note,
    QuizAttempt,
    RecordingPosition,
    ReviewItem,
    UnitCompletion,
)
from tssite.reminders.models import InboundMessage, OutboundMessage
from tssite.retired import (
    get_class_audio_location,
    get_talmud_audio_location,
    get_teamim_audio_location,
)
from tssite.schedules.models import Schedule, ScheduleFollow, SchedulePause
from tssite.transcripts.models import (
    PasukMarker,
    RecordingChapter,
    ShiurNote,
    Transcript,
    TranscriptSegment,
    WordTiming,
)

__all__ = [
    "Answer",
    "Book",
    "BookGroup",
    "BookIntro",
    "Corpus",
    "DailyPost",
    "DiscussionPrompt",
    "ExternalLink",
    "ExternalResource",
    "Flashcard",
    "Highlight",
    "Image",
    "ImageSuggestion",
    "ImageUse",
    "InboundMessage",
    "LearnerSettings",
    "LearningDay",
    "MediaStatus",
    "Note",
    "OutboundMessage",
    "Part",
    "PasukMarker",
    "PerekSummary",
    "Place",
    "PlaceMention",
    "Playlist",
    "PlaylistItem",
    "Question",
    "Quiz",
    "QuizAttempt",
    "QuizQuestion",
    "Recap",
    "Recording",
    "RecordingChapter",
    "RecordingPosition",
    "ReviewItem",
    "Schedule",
    "ScheduleFollow",
    "SchedulePause",
    "Series",
    "ShiurNote",
    "Sponsor",
    "Teacher",
    "TeacherQuestion",
    "TeamimReading",
    "Transcript",
    "TranscriptSegment",
    "TranscriptChunk",
    "Unit",
    "UnitCompletion",
    "Video",
    "VideoLink",
    "WordTiming",
    "get_class_audio_location",
    "get_talmud_audio_location",
    "get_teamim_audio_location",
]
