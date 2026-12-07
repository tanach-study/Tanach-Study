"""People: the teachers and readers who record the classes."""

from django.db import models


class Teacher(models.Model):
    class Tradition(models.TextChoices):
        UNSPECIFIED = "", "Not set"
        SEPHARDIC = "sephardic", "Sephardic"
        ASHKENAZIC = "ashkenazic", "Ashkenazic"

    id = models.BigAutoField(primary_key=True)
    title = models.CharField(max_length=20)
    fname = models.CharField(max_length=40)
    mname = models.CharField(max_length=10, default=None, null=True, blank=True)
    lname = models.CharField(max_length=40)
    short_bio = models.CharField(max_length=256)
    long_bio = models.TextField()
    image_url = models.CharField(max_length=1024, null=True, blank=True)
    image = models.FileField(upload_to="uploads/", null=True, blank=True)
    # Release 4 (spec 26). The slug is what /teachers/<slug>/ uses; it is
    # back-filled by `backfill_teacher_slugs`, not by the migration, and is unique
    # once set. `tradition` is what lists sort on, so Sephardic teachers come first.
    slug = models.CharField(max_length=128, blank=True, default="", db_default="")
    tradition = models.CharField(
        max_length=16,
        choices=Tradition.choices,
        blank=True,
        default=Tradition.UNSPECIFIED,
        db_default=Tradition.UNSPECIFIED,
    )
    website_url = models.URLField(max_length=512, blank=True, default="", db_default="")
    podcast_url = models.URLField(max_length=512, blank=True, default="", db_default="")
    youtube_url = models.URLField(max_length=512, blank=True, default="", db_default="")
    articles_url = models.URLField(
        max_length=512, blank=True, default="", db_default=""
    )
    is_active = models.BooleanField(default=True, db_default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["slug"],
                condition=~models.Q(slug=""),
                name="teacher_slug_unique_when_set",
            )
        ]

    def __str__(self) -> str:
        if self.mname:
            return f"{self.title} {self.fname} {self.mname} {self.lname}"
        return f"{self.title} {self.fname} {self.lname}"

    @property
    def teacher_string(self) -> str:
        string = ""
        if self.mname:
            title = self.title.replace(".", "").lower()
            first = self.fname.lower()
            middle = self.mname.replace(".", "").lower()
            last = self.lname.lower()
            string = f"{title}-{first}-{middle}-{last}"
        else:
            title = self.title.replace(".", "").lower()
            first = self.fname.lower()
            last = self.lname.lower()
            string = f"{title}-{first}-{last}"
        return string
