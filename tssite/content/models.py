"""Summaries of perakim and the daily posts.

Both are written by staff in the admin and shown on public pages only once
published. Neither belongs to a learner: deleting the user who wrote one keeps
it (`created_by` becomes null).
"""

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone

from tssite.library.api import Book, Unit
from tssite.media.api import Recording


class Language(models.TextChoices):
    ENGLISH = "en", "English"
    HEBREW = "he", "Hebrew"


class Status(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class PerekSummary(models.Model):
    """The summary of one perek (a unit) in one language, from one source."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="summaries", on_delete=models.CASCADE)
    language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.ENGLISH
    )
    body = models.TextField()
    # Where it comes from: "Tanach Study", "שניים ליום, Yeshivat Har Etzion"...
    source_name = models.CharField(max_length=128, default="Tanach Study")
    source_url = models.URLField(blank=True, default="")
    credit = models.CharField(max_length=256, blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name_plural = "perek summaries"
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "language", "source_name"],
                name="one_summary_per_unit_language_source",
            )
        ]

    def __str__(self) -> str:
        return f"{self.unit} ({self.language}, {self.source_name})"


class DailyPost(models.Model):
    """What staff write once for a schedule's day; the site, the email and the
    WhatsApp message all read it. `day` is a date in the schedule's time zone."""

    id = models.BigAutoField(primary_key=True)
    day = models.DateField()
    # A string reference: content sits below schedules, so it does not import it
    schedule = models.ForeignKey(
        "tssite.Schedule", related_name="daily_posts", on_delete=models.CASCADE
    )
    title = models.CharField(max_length=256, blank=True, default="")
    body_en = models.TextField(blank=True, default="")
    body_he = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "day"], name="one_post_per_schedule_day"
            )
        ]

    def __str__(self) -> str:
        return f"{self.day}: {self.title or self.schedule_id}"


class BookIntro(models.Model):
    """The introduction to a sefer, in one language: a short summary for the
    sefer page, the longer text for the page of intros, a timeline and the key
    people (one entry per line, "year or name | what"), and a map."""

    id = models.BigAutoField(primary_key=True)
    book = models.ForeignKey(Book, related_name="intros", on_delete=models.CASCADE)
    language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.ENGLISH
    )
    summary = models.TextField(blank=True, default="", db_default="")
    body = models.TextField(blank=True, default="", db_default="")
    timeline = models.TextField(blank=True, default="", db_default="")
    key_people = models.TextField(blank=True, default="", db_default="")
    map_url = models.URLField(max_length=512, blank=True, default="", db_default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["book", "language"], name="one_intro_per_book_language"
            )
        ]

    def __str__(self) -> str:
        return f"{self.book} ({self.language})"


class ExternalResource(models.Model):
    """A site or tool we link to (Sefaria, AlHaTorah, Har Etzion...), with what
    we may do with it: nothing, link to it, quote an excerpt, embed it or
    republish it in full. `link-only` until a person records permission."""

    class Kind(models.TextChoices):
        AUDIO = "audio", "Audio"
        VIDEO = "video", "Video"
        TEXT = "text", "Text"
        MAP = "map", "Map"
        TOOL = "tool", "Tool"
        TEACHER = (
            "teacher",
            "An outside teacher (shown as another teacher on the perek)",
        )

    class Permission(models.TextChoices):
        NONE = "none", "None (do not link)"
        LINK_ONLY = "link-only", "Link only"
        EXCERPT = "excerpt", "Excerpt and link"
        EMBED = "embed", "Embed"
        FULL = "full", "Full text"

    id = models.BigAutoField(primary_key=True)
    key = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=128)
    site = models.URLField(max_length=512, blank=True, default="", db_default="")
    kind = models.CharField(
        max_length=16, choices=Kind.choices, default=Kind.TEXT, db_default=Kind.TEXT
    )
    credit = models.CharField(max_length=256, blank=True, default="", db_default="")
    permission = models.CharField(
        max_length=16,
        choices=Permission.choices,
        default=Permission.LINK_ONLY,
        db_default=Permission.LINK_ONLY,
    )
    permission_note = models.TextField(blank=True, default="", db_default="")
    # A link pattern with {sefer} and {perek} placeholders, when the site has one
    url_template = models.CharField(
        max_length=512, blank=True, default="", db_default=""
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ExternalLink(models.Model):
    """One page of an outside resource about a sefer, a perek (`unit`), a mishna
    or a daf, with a one or two line synopsis of what it asks or presents. Only
    `published` links with a synopsis are shown."""

    id = models.BigAutoField(primary_key=True)
    resource = models.ForeignKey(
        ExternalResource, related_name="links", on_delete=models.CASCADE
    )
    book = models.ForeignKey(
        Book,
        related_name="external_links",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    unit = models.ForeignKey(
        Unit,
        related_name="external_links",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    mishna_ref = models.CharField(max_length=64, blank=True, default="", db_default="")
    daf_ref = models.CharField(max_length=64, blank=True, default="", db_default="")
    url = models.URLField(max_length=1024)
    title = models.CharField(max_length=256, blank=True, default="", db_default="")
    synopsis = models.TextField(blank=True, default="", db_default="")
    language = models.CharField(max_length=2, blank=True, default="", db_default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    sort = models.PositiveIntegerField(default=0, db_default=0)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sort", "id"]
        indexes = [models.Index(fields=["unit", "status"], name="extlink_unit_status")]

    def __str__(self) -> str:
        return self.title or self.url


class ReviewedContent(models.Model):
    """What every study-content row shares (Track D: discussion prompts, recaps,
    flashcards, quizzes). Nothing is shown on a page, an email or a printout
    until a person has reviewed and published it (C-15); a row drafted by an AI
    provider (D-18) says so in `ai_drafted` and `source_note`."""

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    ai_drafted = models.BooleanField(default=False, db_default=False)
    # Where it came from: "Drafted by fake from the published summary", a book...
    source_note = models.CharField(
        max_length=512, blank=True, default="", db_default=""
    )
    created_at = models.DateTimeField(default=timezone.now, db_default=Now())

    class Meta:
        abstract = True


class DiscussionPrompt(ReviewedContent):
    """A question for further discussion on a perek or a parasha (J6), or a
    family question for the שבת table with a short answer (J38j)."""

    class Audience(models.TextChoices):
        FAMILY = "family", "Family"
        ADULT = "adult", "Adults"

    class Kind(models.TextChoices):
        DISCUSSION = "discussion", "Further discussion"
        MODERN = "modern", "Modern relevance"
        SHABBAT_TABLE = "shabbat_table", "Shabbat table"

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(
        Unit,
        related_name="discussion_prompts",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    # A parasha by its slug ("vayeshev"), for questions on the week's reading
    parasha_slug = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )
    audience = models.CharField(
        max_length=8,
        choices=Audience.choices,
        default=Audience.ADULT,
        db_default=Audience.ADULT,
    )
    kind = models.CharField(
        max_length=16,
        choices=Kind.choices,
        default=Kind.DISCUSSION,
        db_default=Kind.DISCUSSION,
    )
    text_en = models.TextField(blank=True, default="", db_default="")
    text_he = models.TextField(blank=True, default="", db_default="")
    answer_en = models.TextField(blank=True, default="", db_default="")
    answer_he = models.TextField(blank=True, default="", db_default="")
    credit = models.CharField(max_length=256, blank=True, default="", db_default="")
    sort = models.PositiveSmallIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["sort", "id"]
        indexes = [
            models.Index(fields=["unit", "status"], name="prompt_unit_status"),
            models.Index(fields=["parasha_slug", "status"], name="prompt_parasha"),
        ]

    def __str__(self) -> str:
        where = self.parasha_slug or str(self.unit_id)
        return f"{self.get_kind_display()} on {where}: {(self.text_en or self.text_he)[:60]}"


class Recap(ReviewedContent):
    """'What did I learn' (J38k, spec 62): three short lines on a perek, shown
    after the learner marks it learned. One per perek and language."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="recaps", on_delete=models.CASCADE)
    language = models.CharField(max_length=2, default="en", db_default="en")
    lines = models.JSONField(default=list, blank=True, db_default=[])

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "language"], name="recap_one_per_unit_language"
            )
        ]

    def __str__(self) -> str:
        return f"Recap of {self.unit_id} ({self.language})"


class Flashcard(ReviewedContent):
    """A card on a perek: a question on the front, the answer on the back
    (spec 62). Cards feed the review a week and a month after learning; a card
    may point at the moment in a class it came from."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="flashcards", on_delete=models.CASCADE)
    language = models.CharField(max_length=2, default="en", db_default="en")
    front = models.TextField(blank=True, default="", db_default="")
    back = models.TextField(blank=True, default="", db_default="")
    recording = models.ForeignKey(
        Recording,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    at_ms = models.PositiveIntegerField(null=True, blank=True)
    sort = models.PositiveSmallIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["sort", "id"]
        indexes = [
            models.Index(fields=["unit", "status"], name="flashcard_unit_status")
        ]

    def __str__(self) -> str:
        return f"Card on {self.unit_id}: {self.front[:60]}"


class Quiz(ReviewedContent):
    """A short quiz on a perek, a sefer or a parasha (J5a, spec 63). Shown on
    /quizzes/ once a person has reviewed and published it (C-15, D-26)."""

    class Scope(models.TextChoices):
        PEREK = "perek", "Perek"
        SEFER = "sefer", "Sefer"
        PARASHA = "parasha", "Parasha"

    id = models.BigAutoField(primary_key=True)
    scope = models.CharField(
        max_length=8, choices=Scope.choices, default=Scope.PEREK, db_default=Scope.PEREK
    )
    book = models.ForeignKey(
        Book, related_name="+", on_delete=models.CASCADE, null=True, blank=True
    )
    unit = models.ForeignKey(
        Unit, related_name="quizzes", on_delete=models.CASCADE, null=True, blank=True
    )
    parasha_slug = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )
    title = models.CharField(max_length=256, blank=True, default="", db_default="")
    title_he = models.CharField(max_length=256, blank=True, default="", db_default="")
    # "Questions by R. Nathan Dweck, with permission" (J5d)
    credit = models.CharField(max_length=256, blank=True, default="", db_default="")
    sort = models.PositiveSmallIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["sort", "id"]
        indexes = [models.Index(fields=["status", "scope"], name="quiz_status_scope")]

    def __str__(self) -> str:
        return self.title or f"Quiz {self.pk}"


class QuizQuestion(models.Model):
    """One question of a quiz. `choices` is a list of strings; `answer` is
    `[i]`, the index of the right choice (multiple choice, who said it), or for
    "order the events" the choices are stored in the right order and `answer`
    is []. Map
    questions wait for spec 44's places. A custom question gives the Sephardic
    custom as the answer and notes the Ashkenazi one."""

    class Kind(models.TextChoices):
        MULTIPLE_CHOICE = "mc", "Multiple choice"
        ORDER = "order", "Put in order"
        WHO_SAID = "who_said", "Who said it"
        MAP = "map", "Map (waits on spec 44)"

    id = models.BigAutoField(primary_key=True)
    quiz = models.ForeignKey(Quiz, related_name="questions", on_delete=models.CASCADE)
    kind = models.CharField(
        max_length=8,
        choices=Kind.choices,
        default=Kind.MULTIPLE_CHOICE,
        db_default=Kind.MULTIPLE_CHOICE,
    )
    language = models.CharField(max_length=2, default="en", db_default="en")
    prompt = models.TextField(blank=True, default="", db_default="")
    choices = models.JSONField(default=list, blank=True, db_default=[])
    answer = models.JSONField(default=list, blank=True, db_default=[])
    explanation = models.TextField(blank=True, default="", db_default="")
    ashkenazi_note = models.TextField(blank=True, default="", db_default="")
    recording = models.ForeignKey(
        Recording, related_name="+", on_delete=models.SET_NULL, null=True, blank=True
    )
    at_ms = models.PositiveIntegerField(null=True, blank=True)
    modern_relevance = models.BooleanField(default=False, db_default=False)
    author = models.CharField(max_length=256, blank=True, default="", db_default="")
    sort = models.PositiveSmallIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["sort", "id"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.prompt[:60]}"
