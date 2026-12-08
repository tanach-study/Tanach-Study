"""Helpers for tests: build a recording and the nodes above it in one call."""

import datetime

from django.contrib.auth.models import User
from django.utils import timezone

from tssite.models import (
    Book,
    BookGroup,
    Corpus,
    Image,
    ImageUse,
    Part,
    Recording,
    Series,
    Teacher,
    Unit,
)

# The corpus numbers the schedules and feeds rely on (the old division_sequence).
CORPUS_SEQUENCE = {
    "torah": 1,
    "neviim_rishonim": 2,
    "neviim_aharonim": 3,
    "tere_assar": 4,
    "ketuvim": 5,
    "mishna": 6,
    "parasha": 7,
    "talmud": 7,
}


def make_recording(
    *,
    division: str = "neviim_rishonim",
    segment: str = "",
    section: str = "yehoshua",
    section_title: str | None = "Yehoshua",
    unit: str = "1",
    unit_title: str | None = None,
    part: str = "",
    series: str = "first",
    teacher: Teacher | None = None,
    date: datetime.datetime | None = None,
    audio: str | None = None,
    audio_url: str | None = None,
    video_url: str | None = None,
    media_status: str = "unchecked",
    audio_bytes: int | None = None,
) -> Recording:
    corpus, _ = Corpus.objects.get_or_create(
        key=division, defaults={"sequence": CORPUS_SEQUENCE.get(division)}
    )
    group, _ = BookGroup.objects.get_or_create(corpus=corpus, slug=segment)
    book, _ = Book.objects.get_or_create(
        group=group, slug=section, defaults={"title": section_title}
    )
    unit_row, _ = Unit.objects.get_or_create(
        book=book,
        slug=unit,
        defaults={
            "title": unit_title,
            "sequence": int(unit) if unit.isdigit() else None,
        },
    )
    part_row, _ = Part.objects.get_or_create(unit=unit_row, slug=part)
    series_row, _ = Series.objects.get_or_create(corpus=corpus, slug=series)
    return Recording.objects.create(
        part=part_row,
        series=series_row,
        teacher=teacher,
        date=date,
        audio=audio,
        audio_url=audio_url,
        video_url=video_url,
        media_status=media_status,
        audio_bytes=audio_bytes,
    )


# Google sign-in switched on for a test, without real credentials: /accounts/ is
# a 404 while it is off. Use with override_settings(**GOOGLE_ON).
GOOGLE_ON: dict[str, object] = {
    "GOOGLE_LOGIN_ENABLED": True,
    "ACCOUNTS_HOST": "",
    "SOCIALACCOUNT_PROVIDERS": {
        "google": {
            "APPS": [{"client_id": "test-id", "secret": "test-secret"}],
            "SCOPE": ["openid", "profile", "email"],
        }
    },
}


def make_learner(username: str = "dina", **extra: object) -> User:
    """A signed-up learner (no password, like a Google account)."""
    user = User.objects.create_user(
        username,
        email=f"{username}@example.com",
        first_name=username.title(),
        **extra,  # type: ignore[arg-type]  # create_user's extra fields are model fields
    )
    user.set_unusable_password()
    user.save()
    return user


# File storage that builds CDN URLs without any AWS access, for tests of pages
# that print audio URLs. Use with override_settings(**CDN_STORAGE).
CDN_STORAGE: dict[str, object] = {
    "STORAGES": {
        "default": {
            "BACKEND": "storages.backends.s3boto3.S3Boto3Storage",
            "OPTIONS": {"bucket_name": "test", "custom_domain": "cdn.example.com"},
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
}


def make_image(
    ref: str = "shoftim-06-1",
    *,
    review_status: str = Image.ReviewStatus.APPROVED,
    sensitive: bool = False,
    reviewed: bool | None = None,
    **fields: str | int | bool | User | None,
) -> Image:
    """A picture for a test. `reviewed` (default: whenever it is approved) gives it
    the reviewer and time that a real approval records."""
    if reviewed is None:
        reviewed = review_status == Image.ReviewStatus.APPROVED
    values: dict[str, object] = {
        "cdn_key": f"assets/images/test/{ref}.jpg",
        "thumb_cdn_key": f"assets/images/test/thumbs/{ref}.jpg",
        "width": 1600,
        "height": 1067,
        "thumb_width": 480,
        "thumb_height": 320,
        "title_en": "A rock-cut winepress",
        "author": "Tombah",
        "licence": Image.Licence.CC_BY_SA_4_0,
        "licence_url": "https://creativecommons.org/licenses/by-sa/4.0/",
        "source_name": "Wikimedia Commons",
        "source_url": "https://commons.wikimedia.org/wiki/File:Winepress.jpg",
        "attribution": "Tombah, CC BY-SA 4.0, via Wikimedia Commons",
    }
    values.update(fields)
    image = Image(ref=ref, review_status=review_status, sensitive=sensitive, **values)
    if reviewed:
        image.reviewed_at = timezone.now()
    image.save()
    return image


def make_use(
    image: Image,
    book: Book,
    chapter: int = 6,
    verse_start: int = 11,
    verse_end: int | None = None,
    *,
    status: str = ImageUse.Status.CONFIRMED,
    **fields: str | int,
) -> ImageUse:
    return ImageUse.objects.create(
        image=image,
        book=book,
        chapter=chapter,
        verse_start=verse_start,
        verse_end=verse_start if verse_end is None else verse_end,
        status=status,
        **fields,
    )
