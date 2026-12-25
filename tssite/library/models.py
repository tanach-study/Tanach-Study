"""The library: the structure of what is studied, with no recordings and no text.

    Corpus      torah, neviim_rishonim, ..., mishna, talmud, parasha (Parasha Plus)
      BookGroup   a seder (Mishna, Talmud) or a track (Parasha Plus: midrash, rashi...);
                  one unnamed group (slug "") for the corpora that have none
        Book        a sefer or a masechet
          Unit        a perek, a parasha or a daf
            Part        a part of a parasha, a mishna, an a/b half of a perek;
                        slug "" is the whole unit

Each level keeps its own name ("Seder"), title ("Moed"), sequence and sponsor, once,
instead of copying them onto every recording. A verse is addressed by
(book, chapter, verse) integers; the text itself is not stored here (see
`tssite.library.texts`).

Text fields that the old `Class` model allowed to be empty or null stay nullable:
the pages and feeds print an empty string and a missing value differently, and
this migration must not change what they print.
"""

from django.db import models


class Sponsor(models.Model):
    """A dedication ("In memory of ..."), stored once however many nodes carry it."""

    id = models.BigAutoField(primary_key=True)
    text = models.TextField(unique=True)

    def __str__(self) -> str:
        return self.text


class _Node(models.Model):
    """What every level of the tree has."""

    name = models.CharField(max_length=256, null=True, blank=True)
    title = models.CharField(max_length=256, null=True, blank=True)
    sequence = models.IntegerField(null=True, blank=True)
    sponsor = models.ForeignKey(
        Sponsor,
        related_name="+",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        abstract = True


class Corpus(_Node):
    key = models.CharField(max_length=64, primary_key=True)

    class Meta:
        verbose_name_plural = "corpora"
        ordering = ["sequence", "key"]

    def __str__(self) -> str:
        return self.title or self.key


class BookGroup(_Node):
    id = models.BigAutoField(primary_key=True)
    corpus = models.ForeignKey(Corpus, related_name="groups", on_delete=models.CASCADE)
    slug = models.CharField(max_length=256, blank=True)

    class Meta:
        ordering = ["corpus", "sequence", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["corpus", "slug"], name="unique_group_slug_per_corpus"
            )
        ]

    def __str__(self) -> str:
        return f"{self.corpus_id} {self.title or self.slug}".strip()


class Book(_Node):
    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(BookGroup, related_name="books", on_delete=models.CASCADE)
    slug = models.CharField(max_length=256)

    class Meta:
        ordering = ["group", "sequence", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "slug"], name="unique_book_slug_per_group"
            )
        ]

    def __str__(self) -> str:
        return self.title or self.slug


class Unit(_Node):
    id = models.BigAutoField(primary_key=True)
    book = models.ForeignKey(Book, related_name="units", on_delete=models.CASCADE)
    slug = models.CharField(max_length=256)

    class Meta:
        ordering = ["book", "sequence", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["book", "slug"], name="unique_unit_slug_per_book"
            )
        ]

    def __str__(self) -> str:
        return f"{self.book} {self.slug}"


class Part(_Node):
    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="parts", on_delete=models.CASCADE)
    slug = models.CharField(max_length=256, blank=True)
    # The passage a part of a parasha covers. The old data keeps these as text.
    start_chapter = models.CharField(max_length=256, null=True, blank=True)
    start_verse = models.CharField(max_length=256, null=True, blank=True)
    end_chapter = models.CharField(max_length=256, null=True, blank=True)
    end_verse = models.CharField(max_length=256, null=True, blank=True)

    class Meta:
        ordering = ["unit", "sequence", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "slug"], name="unique_part_slug_per_unit"
            )
        ]

    def __str__(self) -> str:
        return f"{self.unit} {self.slug}".strip()


class Series(_Node):
    """Which round of a corpus a recording belongs to (first, second); slug "" is none."""

    id = models.BigAutoField(primary_key=True)
    corpus = models.ForeignKey(Corpus, related_name="series", on_delete=models.CASCADE)
    slug = models.CharField(max_length=256, blank=True)

    class Meta:
        verbose_name_plural = "series"
        ordering = ["corpus", "sequence", "slug"]
        constraints = [
            models.UniqueConstraint(
                fields=["corpus", "slug"], name="unique_series_slug_per_corpus"
            )
        ]

    def __str__(self) -> str:
        return f"{self.corpus_id} {self.title or self.slug}".strip()


class SummaryLanguage(models.TextChoices):
    ENGLISH = "en", "English"
    HEBREW = "he", "Hebrew"


class SummaryStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class PerekSummary(models.Model):
    """The daily summary of one perek, in one language, as posted in the WhatsApp
    group. Staff enter or import it as a draft; pages show only published ones.
    How it is credited is `tssite.library.summaries.CREDIT`."""

    id = models.BigAutoField(primary_key=True)
    unit = models.ForeignKey(Unit, related_name="summaries", on_delete=models.CASCADE)
    language = models.CharField(
        max_length=2,
        choices=SummaryLanguage.choices,
        default=SummaryLanguage.ENGLISH,
        db_default=SummaryLanguage.ENGLISH,
    )
    body = models.TextField()
    # The day it was posted in the group, if known
    posted_on = models.DateField(null=True, blank=True)
    # Where the full summary can be read, if it is online
    source_url = models.URLField(blank=True, default="", db_default="")
    status = models.CharField(
        max_length=16,
        choices=SummaryStatus.choices,
        default=SummaryStatus.DRAFT,
        db_default=SummaryStatus.DRAFT,
    )
    published_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "perek summaries"
        ordering = ["unit", "language"]
        constraints = [
            models.UniqueConstraint(
                fields=["unit", "language"], name="one_summary_per_unit_language"
            )
        ]

    def __str__(self) -> str:
        return f"{self.unit} ({self.language})"
