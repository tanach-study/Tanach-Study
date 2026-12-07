"""The image library: pictures, and the pesukim they illustrate."""

from collections.abc import Iterable

from django.conf import settings
from django.db import models
from django.db.models.base import ModelBase
from django.db.models.functions import Now

from tssite.library.api import Book

REVIEWERS_GROUP = "Image reviewers"
"""Members of this group (and only they) may approve a sensitive image."""

TANACH_CORPORA = ("neviim_rishonim", "neviim_aharonim", "tere_assar", "ketuvim")
"""The library corpora a perek of Nach lives in (as in `web.views.tanach`)."""

LICENCE_NAMES: dict[str, str] = {
    "PD": "Public domain",
    "CC0": "CC0 1.0",
    "CC-BY-2.0": "CC BY 2.0",
    "CC-BY-2.5": "CC BY 2.5",
    "CC-BY-3.0": "CC BY 3.0",
    "CC-BY-4.0": "CC BY 4.0",
    "CC-BY-SA-2.0": "CC BY-SA 2.0",
    "CC-BY-SA-2.5": "CC BY-SA 2.5",
    "CC-BY-SA-3.0": "CC BY-SA 3.0",
    "CC-BY-SA-4.0": "CC BY-SA 4.0",
    "CC-BY-NC-SA-4.0": "CC BY-NC-SA 4.0",
    "permission": "Used with permission",
    "purchased": "Licensed (purchased)",
}


class Image(models.Model):
    class Licence(models.TextChoices):
        PD = "PD", LICENCE_NAMES["PD"]
        CC0 = "CC0", LICENCE_NAMES["CC0"]
        CC_BY_2_0 = "CC-BY-2.0", LICENCE_NAMES["CC-BY-2.0"]
        CC_BY_2_5 = "CC-BY-2.5", LICENCE_NAMES["CC-BY-2.5"]
        CC_BY_3_0 = "CC-BY-3.0", LICENCE_NAMES["CC-BY-3.0"]
        CC_BY_4_0 = "CC-BY-4.0", LICENCE_NAMES["CC-BY-4.0"]
        CC_BY_SA_2_0 = "CC-BY-SA-2.0", LICENCE_NAMES["CC-BY-SA-2.0"]
        CC_BY_SA_2_5 = "CC-BY-SA-2.5", LICENCE_NAMES["CC-BY-SA-2.5"]
        CC_BY_SA_3_0 = "CC-BY-SA-3.0", LICENCE_NAMES["CC-BY-SA-3.0"]
        CC_BY_SA_4_0 = "CC-BY-SA-4.0", LICENCE_NAMES["CC-BY-SA-4.0"]
        CC_BY_NC_SA_4_0 = "CC-BY-NC-SA-4.0", LICENCE_NAMES["CC-BY-NC-SA-4.0"]
        PERMISSION = "permission", LICENCE_NAMES["permission"]
        PURCHASED = "purchased", LICENCE_NAMES["purchased"]

    class Kind(models.TextChoices):
        PHOTO = "photo", "Photo"
        DRAWING = "drawing", "Drawing"
        MAP = "map", "Map"
        AI = "ai", "Illustration (AI)"
        STILL_3D = "3d-still", "3D still"

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.BigAutoField(primary_key=True)
    # The importer's stable id ("shoftim-06-1"), so importing again updates a
    # picture instead of adding it twice. Null for pictures added by hand.
    ref = models.CharField(max_length=128, unique=True, null=True, blank=True)
    # Key of the file on the CDN, under assets/images/ (never in the repo)
    cdn_key = models.CharField(max_length=512, unique=True)
    # A small copy for the thumbnail strip; blank means use the full file
    thumb_cdn_key = models.CharField(max_length=512, blank=True, db_default="")
    width = models.PositiveIntegerField(db_default=0)
    height = models.PositiveIntegerField(db_default=0)
    thumb_width = models.PositiveIntegerField(db_default=0)
    thumb_height = models.PositiveIntegerField(db_default=0)
    title_en = models.CharField(max_length=512, blank=True, db_default="")
    title_he = models.CharField(max_length=512, blank=True, db_default="")
    description = models.TextField(blank=True, db_default="")

    # Credit: author, licence, source (shown under every picture)
    author = models.CharField(max_length=512, blank=True, db_default="")
    licence = models.CharField(max_length=32, choices=Licence.choices)
    licence_name = models.CharField(max_length=64, blank=True, db_default="")
    licence_url = models.URLField(max_length=1000, blank=True, db_default="")
    source_name = models.CharField(max_length=256, blank=True, db_default="")
    source_url = models.URLField(max_length=1000, blank=True, db_default="")
    # Where the original file was found (for staff; not shown)
    file_url = models.URLField(max_length=1000, blank=True, db_default="")
    # The attribution wording the source asks for, for the credits page
    attribution = models.TextField(blank=True, db_default="")
    # "Cropped from stereograph": CC BY-SA and the like need adaptations noted
    adaptation_note = models.CharField(max_length=256, blank=True, db_default="")
    # Anything a reviewer should know about the rights (for staff; not shown)
    rights_note = models.TextField(blank=True, db_default="")
    kind = models.CharField(
        max_length=16, choices=Kind.choices, db_default=Kind.PHOTO.value
    )

    # Review: nothing shows until approved; a sensitive picture needs a reviewer
    sensitive = models.BooleanField(db_default=False)
    rav_flag_type = models.CharField(max_length=128, blank=True, db_default="")
    rav_flag_note = models.TextField(blank=True, db_default="")
    review_status = models.CharField(
        max_length=16,
        choices=ReviewStatus.choices,
        db_default=ReviewStatus.PENDING.value,
        db_index=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True, db_default="")
    # An AI illustration (kind "ai", spec 43): made outside the site, uploaded with
    # the tool, the prompt and the date it was made, which are shown to the reviewer
    ai_model = models.CharField(max_length=256, blank=True, db_default="")
    ai_prompt = models.TextField(blank=True, db_default="")
    ai_made_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ["ref", "id"]
        constraints = [
            # Belt and braces behind the admin and `review.approve`: a sensitive
            # picture cannot be marked approved without a review timestamp.
            models.CheckConstraint(
                condition=~models.Q(
                    review_status="approved",
                    sensitive=True,
                    reviewed_at__isnull=True,
                ),
                name="images_sensitive_approval_needs_review",
            )
        ]

    def __str__(self) -> str:
        return self.title_en or self.title_he or self.cdn_key

    def save(
        self,
        *,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        # An AI illustration is always sensitive (D-2, D-27): only a reviewer may
        # approve it, whichever way it was created.
        # (`sensitive` may still be a database default here, which is truthy: set it.)
        if self.kind == self.Kind.AI.value and self.sensitive is not True:
            self.sensitive = True
            if update_fields is not None:
                update_fields = {*update_fields, "sensitive"}
        super().save(
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=update_fields,
        )

    @property
    def is_flagged(self) -> bool:
        return bool(self.sensitive or self.rav_flag_type)


class ImageUse(models.Model):
    """A picture attached to a passage of one perek (a verse, or a run of verses)."""

    class Status(models.TextChoices):
        SUGGESTED = "suggested", "Suggested"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    id = models.BigAutoField(primary_key=True)
    image = models.ForeignKey(Image, related_name="uses", on_delete=models.CASCADE)
    book = models.ForeignKey(Book, related_name="image_uses", on_delete=models.CASCADE)
    chapter = models.PositiveSmallIntegerField()
    verse_start = models.PositiveSmallIntegerField()
    verse_end = models.PositiveSmallIntegerField()
    # The word the picture shows (e.g. גת), when it illustrates one
    word = models.CharField(max_length=128, blank=True, db_default="")
    caption_en = models.CharField(max_length=512, blank=True, db_default="")
    caption_he = models.CharField(max_length=512, blank=True, db_default="")
    # Why it helps a learner picture the passage
    why = models.TextField(blank=True, db_default="")
    sort = models.IntegerField(db_default=0)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        db_default=Status.SUGGESTED.value,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["book", "chapter", "sort", "verse_start", "id"]
        indexes = [
            models.Index(fields=["book", "chapter"], name="images_use_book_chapter")
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(verse_end__gte=models.F("verse_start")),
                name="images_use_verse_order",
            ),
            models.UniqueConstraint(
                fields=["image", "book", "chapter", "verse_start", "verse_end"],
                name="images_use_unique_passage",
            ),
        ]

    def __str__(self) -> str:
        span = (
            str(self.verse_start)
            if self.verse_start == self.verse_end
            else f"{self.verse_start}-{self.verse_end}"
        )
        return f"{self.image_id} on {self.book_id} {self.chapter}:{span}"


class ImageSuggestion(models.Model):
    """A proposed match of a picture to one pasuk, from data or a ranker.

    Kept apart from `ImageUse` so a rejected suggestion is remembered and never
    proposed again. A suggestion is never shown to the public; a person confirms
    it, which creates (or confirms) an `ImageUse` (spec 43).
    """

    class Method(models.TextChoices):
        MARBLE = "marble", "UBS MARBLE"
        ACAI = "acai", "ACAI realia"
        OPENBIBLE = "openbible", "OpenBible places"
        AI = "ai", "AI ranker"

    class Status(models.TextChoices):
        SUGGESTED = "suggested", "Suggested"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    id = models.BigAutoField(primary_key=True)
    image = models.ForeignKey(
        Image, related_name="suggestions", on_delete=models.CASCADE
    )
    book = models.ForeignKey(
        Book, related_name="image_suggestions", on_delete=models.CASCADE
    )
    chapter = models.PositiveSmallIntegerField()
    verse = models.PositiveSmallIntegerField()
    score = models.FloatField(db_default=0)
    method = models.CharField(max_length=16, choices=Method.choices)
    # Why it was proposed (the MARBLE id, the word that matched, the ranker's reason)
    note = models.CharField(max_length=512, blank=True, db_default="")
    status = models.CharField(
        max_length=16, choices=Status.choices, db_default=Status.SUGGESTED.value
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        ordering = ["-score", "book", "chapter", "verse", "id"]
        indexes = [
            models.Index(fields=["book", "chapter"], name="images_sugg_book_chapter")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["image", "book", "chapter", "verse", "method"],
                name="images_suggestion_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.image_id} for {self.book_id} {self.chapter}:{self.verse} ({self.method})"


class Place(models.Model):
    """A place the text names, with where it probably was (OpenBible.info, CC BY 4.0)."""

    id = models.BigAutoField(primary_key=True)
    slug = models.SlugField(max_length=128, unique=True)
    name_en = models.CharField(max_length=256)
    name_he = models.CharField(max_length=256, blank=True, db_default="")
    lat = models.FloatField(null=True, blank=True)
    lon = models.FloatField(null=True, blank=True)
    # OpenBible's own score, 0 to 1000 (higher = more likely the right place)
    confidence = models.PositiveSmallIntegerField(db_default=0)
    openbible_id = models.CharField(max_length=64, blank=True, db_default="")
    # A picture of the place (OpenBible's, or ours), when there is one
    image = models.ForeignKey(
        Image, related_name="places", on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ["name_en", "slug"]

    def __str__(self) -> str:
        return self.name_en


class PlaceMention(models.Model):
    """One place named in one pasuk."""

    id = models.BigAutoField(primary_key=True)
    place = models.ForeignKey(Place, related_name="mentions", on_delete=models.CASCADE)
    book = models.ForeignKey(
        Book, related_name="place_mentions", on_delete=models.CASCADE
    )
    chapter = models.PositiveSmallIntegerField()
    verse = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["book", "chapter", "verse", "place"]
        indexes = [
            models.Index(fields=["book", "chapter"], name="images_place_book_chapter")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["place", "book", "chapter", "verse"],
                name="images_place_mention_unique",
            )
        ]

    def __str__(self) -> str:
        return f"{self.place_id} in {self.book_id} {self.chapter}:{self.verse}"
