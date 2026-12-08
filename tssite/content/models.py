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
