"""Summaries of perakim and the daily posts.

Both are written by staff in the admin and shown on public pages only once
published. Neither belongs to a learner: deleting the user who wrote one keeps
it (`created_by` becomes null).
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from tssite.library.api import Book, Unit
from django.db.models.functions import Now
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


class Dedication(models.Model):
    """A dedication of the learning (spec 59; decision D-28).

    Two kinds of rows:

    - A sponsorship (`personal` False): "Today's learning is dedicated to…" on a
      day, a schedule's day, a perek or a sefer. Requested by a sponsor and shown
      only once staff set it `approved` in the admin. No payment is taken here;
      `payment_ref` is the reference the payment provider was given.
    - A personal dedication (`personal` True): a learner dedicates their own
      learning, or splits a sefer among family for a yahrzeit or שלושים (S26).
      It is shown only on its own unlisted share page (/d/<public_id>/), never
      on the perek pages or Today.

    Deleting the user who asked for one keeps the public text (`created_by`
    becomes null).
    """

    class Kind(models.TextChoices):
        SPONSOR = "sponsor", "Sponsored"
        LEILUI_NISHMAT = "leilui_nishmat", "לעילוי נשמת"
        REFUAH = "refuah", "לרפואה שלמה"
        ZECHUT = "zechut", "לזכות"

    class Scope(models.TextChoices):
        DAY = "day", "A day (every page that day)"
        SCHEDULE_DAY = "schedule_day", "A day of one schedule"
        PEREK = "perek", "A perek"
        SEFER = "sefer", "A sefer"

    class Approval(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    class Payment(models.TextChoices):
        NONE = "none", "No payment (free or to be confirmed)"
        STARTED = "started", "Sent to the payment page"
        PAID = "paid", "Paid (confirmed by staff)"

    id = models.BigAutoField(primary_key=True)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(
        max_length=16,
        choices=Kind.choices,
        default=Kind.LEILUI_NISHMAT,
        db_default=Kind.LEILUI_NISHMAT,
    )
    personal = models.BooleanField(default=False, db_default=False)
    # The whole line as it shows, when staff want to word it themselves
    text = models.TextField(blank=True, default="", db_default="")
    honoree_name = models.CharField(
        max_length=256, blank=True, default="", db_default=""
    )
    # "פלוני בן פלונית", as entered
    honoree_hebrew_name = models.CharField(
        max_length=256, blank=True, default="", db_default=""
    )
    # נ״ע, ע״ה, ז״ל... as chosen (Sephardic forms are offered first)
    honorific = models.CharField(max_length=16, blank=True, default="", db_default="")
    # Who dedicates it, as it shows ("by the Cohen family"); never an email
    dedicated_by = models.CharField(
        max_length=256, blank=True, default="", db_default=""
    )
    scope = models.CharField(
        max_length=16, choices=Scope.choices, default=Scope.SEFER, db_default="sefer"
    )
    book = models.ForeignKey(
        Book,
        related_name="dedications",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    unit = models.ForeignKey(
        Unit,
        related_name="dedications",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    # A date in the schedule's time zone (scope schedule_day) or New York's (day)
    day = models.DateField(null=True, blank=True)
    schedule = models.ForeignKey(
        "tssite.Schedule",
        related_name="dedications",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    status = models.CharField(
        max_length=16,
        choices=Approval.choices,
        default=Approval.PENDING,
        db_default=Approval.PENDING,
    )
    payment = models.CharField(
        max_length=16,
        choices=Payment.choices,
        default=Payment.NONE,
        db_default=Payment.NONE,
    )
    amount_dollars = models.PositiveIntegerField(null=True, blank=True)
    payment_ref = models.CharField(max_length=64, blank=True, default="", db_default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(default=timezone.now)
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "scope", "day"], name="dedication_lookup")
        ]

    def __str__(self) -> str:
        return self.line()

    def line(self) -> str:
        """The dedication as one plain line (the template draws it with <bdi>)."""
        if self.text:
            return self.text
        name = " ".join(
            part for part in (self.honoree_hebrew_name, self.honorific) if part
        )
        who = self.honoree_name or name
        if self.honoree_name and name:
            who = f"{self.honoree_name} ({name})"
        return f"{self.get_kind_display()} {who}".strip()


class LearningShare(models.Model):
    """One perek of a personal dedication, taken by one person (S26).

    `taken_by_name` is the first name they typed, the only thing the public share
    page shows. Done means that learner marked the perek learned (a launch
    `UnitCompletion`) after taking it.
    """

    id = models.BigAutoField(primary_key=True)
    dedication = models.ForeignKey(
        Dedication, related_name="shares", on_delete=models.CASCADE
    )
    unit = models.ForeignKey(Unit, related_name="+", on_delete=models.CASCADE)
    taken_by_name = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )
    taken_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    taken_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["unit__sequence", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["dedication", "unit"], name="one_share_per_dedication_unit"
            )
        ]

    def __str__(self) -> str:
        return f"{self.dedication_id}: {self.unit} ({self.taken_by_name or 'open'})"


class Insight(models.Model):
    """A short insight on a perek or on the פסוקים it discusses (spec 65; J27b,
    J27c). With no verses it is one of the perek's quick bullets (structure or
    intertext, Gush style); with verses it is part of the anthology beside the
    text. Only `published` rows show.

    Our own teachers (`teacher`) come first and show in full; their insight can
    point at the moment in a recording (`recording`, `at_seconds`). An outside
    teacher (`outside_teacher_name`) shows only as far as `permission` allows:
    nothing, or a short excerpt and the link (the J35b default), or the full text
    once permission is recorded (D-10, D-30).
    """

    class Kind(models.TextChoices):
        STRUCTURE = "structure", "Structure"
        INTERTEXT = "intertext", "Intertext"
        ANTHOLOGY = "anthology", "Anthology"

    class Permission(models.TextChoices):
        NONE = "none", "None (do not show)"
        LINK = "link", "Link and a short excerpt"
        EXCERPT = "excerpt", "Excerpt and link"
        FULL = "full", "Full text (permission recorded)"

    class Tradition(models.TextChoices):
        SEPHARDIC = "sephardic", "Sephardic"
        ASHKENAZIC = "ashkenazic", "Ashkenazic"
        OTHER = "", "Not set"

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="insights", on_delete=models.CASCADE)
    verse_start = models.PositiveSmallIntegerField(null=True, blank=True)
    verse_end = models.PositiveSmallIntegerField(null=True, blank=True)
    kind = models.CharField(
        max_length=16,
        choices=Kind.choices,
        default=Kind.ANTHOLOGY,
        db_default=Kind.ANTHOLOGY,
    )
    language = models.CharField(
        max_length=2,
        choices=Language.choices,
        default=Language.ENGLISH,
        db_default=Language.ENGLISH,
    )
    body = models.TextField()
    # What may show of an outside teacher's text under `link` or `excerpt`
    excerpt = models.TextField(blank=True, default="", db_default="")
    teacher = models.ForeignKey(
        "tssite.Teacher",
        related_name="insights",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    outside_teacher_name = models.CharField(
        max_length=128, blank=True, default="", db_default=""
    )
    outside_tradition = models.CharField(
        max_length=16,
        choices=Tradition.choices,
        blank=True,
        default=Tradition.OTHER,
        db_default="",
    )
    source_name = models.CharField(
        max_length=128, blank=True, default="", db_default=""
    )
    source_url = models.URLField(max_length=1024, blank=True, default="", db_default="")
    permission = models.CharField(
        max_length=16,
        choices=Permission.choices,
        default=Permission.LINK,
        db_default=Permission.LINK,
    )
    # The class moment it comes from ("Listen" starts there)
    recording = models.ForeignKey(
        "tssite.Recording",
        related_name="insights",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    at_seconds = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    sort = models.PositiveIntegerField(default=0, db_default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit", "verse_start", "sort", "id"]
        indexes = [models.Index(fields=["unit", "status"], name="insight_unit_status")]

    def __str__(self) -> str:
        where = f":{self.verse_start}" if self.verse_start else ""
        return f"{self.unit}{where} {self.teacher or self.outside_teacher_name}"


class StructureOverlay(models.Model):
    """A literary structure of a perek that a learner can switch on over the text
    (spec 67; J34c): units with titles, chiastic pairs (A B C B' A'), parallels.
    Entered by hand (C-15) from Har Etzion, Herzog or Bar-Ilan studies, always
    shown with its credit. Only `published` ones are offered.

    `units` is a list of {"start_verse", "end_verse", "label", "letter"} with an
    optional "pair_with" (the index of the unit it mirrors); see
    `tssite.content.structures` for the checks.
    """

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="structures", on_delete=models.CASCADE)
    title = models.CharField(max_length=128)
    source_name = models.CharField(max_length=128)
    source_url = models.URLField(max_length=1024, blank=True, default="", db_default="")
    credit = models.CharField(max_length=256, blank=True, default="", db_default="")
    units = models.JSONField(default=list)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    sort = models.PositiveIntegerField(default=0, db_default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["unit", "sort", "id"]

    def __str__(self) -> str:
        return f"{self.unit}: {self.title} ({self.source_name})"


class ReaderSource(models.Model):
    """A weekly parasha writer or publication for the Shabbat reader (spec 68;
    J36a). What may go in the email is set by `permission` (J35b): `link` and
    `excerpt` give a link, at most two sentences of the piece and our own
    synopsis; only `full`, with the permission recorded in `permission_note`,
    may add the PDF. The starter ten (C-14) load unpublished: staff check each
    one before it is offered (`manage.py seed_reader_sources`)."""

    class Tradition(models.TextChoices):
        SEPHARDIC = "sephardic", "Sephardic"
        ASHKENAZIC = "ashkenazic", "Ashkenazic"
        OTHER = "other", "Other"

    class Permission(models.TextChoices):
        LINK = "link", "Link, excerpt and our synopsis"
        EXCERPT = "excerpt", "Excerpt and our synopsis"
        FULL = "full", "Full piece (author's permission recorded)"

    class Language(models.TextChoices):
        ENGLISH = "en", "English"
        HEBREW = "he", "Hebrew"
        BOTH = "both", "Hebrew and English"

    id = models.BigAutoField(primary_key=True)
    key = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=160)
    hebrew_name = models.CharField(
        max_length=160, blank=True, default="", db_default=""
    )
    tradition = models.CharField(
        max_length=16,
        choices=Tradition.choices,
        default=Tradition.OTHER,
        db_default=Tradition.OTHER,
    )
    language = models.CharField(
        max_length=4,
        choices=Language.choices,
        default=Language.ENGLISH,
        db_default=Language.ENGLISH,
    )
    site_url = models.URLField(max_length=1024, blank=True, default="", db_default="")
    # An RSS or Atom feed; empty = items are entered by hand
    feed_url = models.URLField(max_length=1024, blank=True, default="", db_default="")
    permission = models.CharField(
        max_length=8,
        choices=Permission.choices,
        default=Permission.LINK,
        db_default=Permission.LINK,
    )
    permission_note = models.TextField(blank=True, default="", db_default="")
    topics = models.JSONField(default=list, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )
    sort = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["sort", "name"]

    def __str__(self) -> str:
        return self.name


class ReaderWeek(models.Model):
    """One Shabbat's reader. Nothing goes out for the week until staff have
    checked every synopsis and approved it (spec 68)."""

    id = models.BigAutoField(primary_key=True)
    shabbat = models.DateField(unique=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-shabbat"]

    def __str__(self) -> str:
        return f"Shabbat reader for {self.shabbat:%Y-%m-%d}"


class ReaderItem(models.Model):
    """One piece in a week's reader."""

    id = models.BigAutoField(primary_key=True)
    week = models.ForeignKey(ReaderWeek, related_name="items", on_delete=models.CASCADE)
    source = models.ForeignKey(
        ReaderSource, related_name="items", on_delete=models.CASCADE
    )
    title = models.CharField(max_length=300)
    url = models.URLField(max_length=1024)
    language = models.CharField(
        max_length=4,
        choices=ReaderSource.Language.choices,
        default=ReaderSource.Language.ENGLISH,
        db_default=ReaderSource.Language.ENGLISH,
    )
    topics = models.JSONField(default=list, blank=True)
    # As found; the email cuts it to two sentences unless the source is `full`
    excerpt = models.TextField(blank=True, default="", db_default="")
    # Ours, checked by a person before the week is approved
    synopsis = models.TextField(blank=True, default="", db_default="")
    # Only used for `full` sources
    pdf_url = models.URLField(max_length=1024, blank=True, default="", db_default="")
    guid = models.CharField(max_length=512, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["week", "source__sort", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["week", "source", "url"], name="reader_item_once_a_week"
            )
        ]

    def __str__(self) -> str:
        return self.title


class PasukReference(models.Model):
    """'This pasuk is discussed in …' (spec 80, J27d): a book-length or weekly
    work indexed by pasuk, starting from the links Sefaria already has (R. Sacks's
    Covenant and Conversation). Link only: no text of the work is kept."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="references", on_delete=models.CASCADE)
    verse = models.PositiveIntegerField()
    verse_end = models.PositiveIntegerField(null=True, blank=True)
    collection = models.CharField(max_length=160)
    source_title = models.CharField(max_length=300)
    source_url = models.URLField(max_length=1024)
    author = models.CharField(max_length=160, blank=True, default="", db_default="")
    note = models.CharField(max_length=300, blank=True, default="", db_default="")
    provider = models.CharField(max_length=32, blank=True, default="", db_default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
        db_default=Status.DRAFT,
    )

    class Meta:
        ordering = ["unit", "verse", "collection", "source_title"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "verse", "source_url"], name="pasuk_reference_once"
            )
        ]

    def __str__(self) -> str:
        return f"{self.unit} {self.verse}: {self.source_title}"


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
