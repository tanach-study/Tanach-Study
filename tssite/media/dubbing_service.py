"""Making, reviewing and publishing dubs (spec 79).

The AI provider sits behind `DubProvider`; `FakeDubProvider` is the only one
here, because the provider and its budget are Jesse's decision (D-18) and
voice cloning needs each teacher's written consent first (D-22). Whoever wires a
real provider (e.g. CAMB.AI or ElevenLabs dubbing) adds a class with the same
`dub` method; nothing else changes.

A Torah-terms glossary per language goes to the provider so terms such as
Shabbat and Mishkan are kept, not translated, and a person reviews every dub
before anyone hears it.
"""

import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from tssite.media.dubbing import Dub, DubLanguage, TeacherDubConsent
from tssite.media.models import Recording
from tssite.people.api import Teacher

# Kept as they are (Sephardic pronunciation, as the site writes them)
KEEP = (
    "Hashem",
    "Torah",
    "Tanach",
    "Shabbat",
    "Mishkan",
    "Beit HaMikdash",
    "Kohen Gadol",
    "Kohanim",
    "Leviim",
    "mitzvah",
    "mitzvot",
    "halacha",
    "parasha",
    "haftara",
    "perek",
    "pasuk",
    "pesukim",
    "Navi",
    "Neviim",
    "Ketuvim",
    "Midrash",
    "Gemara",
    "Mishna",
    "Rashi",
    "Ramban",
    "Radak",
    "Malbim",
    "teshuva",
    "tefilla",
    "Eretz Yisrael",
    "Yerushalayim",
    "Bnei Yisrael",
    "Am Yisrael",
)

# Hebrew dubs: the same terms in Hebrew script
HEBREW = {
    "Hashem": "השם",
    "Torah": "תורה",
    "Tanach": 'תנ"ך',
    "Shabbat": "שבת",
    "Mishkan": "משכן",
    "Beit HaMikdash": "בית המקדש",
    "Kohen Gadol": "כהן גדול",
    "Kohanim": "כהנים",
    "Leviim": "לויים",
    "mitzvah": "מצוה",
    "mitzvot": "מצוות",
    "halacha": "הלכה",
    "parasha": "פרשה",
    "haftara": "הפטרה",
    "perek": "פרק",
    "pasuk": "פסוק",
    "pesukim": "פסוקים",
    "Navi": "נביא",
    "Neviim": "נביאים",
    "Ketuvim": "כתובים",
    "Midrash": "מדרש",
    "Gemara": "גמרא",
    "Mishna": "משנה",
    "Rashi": 'רש"י',
    "Ramban": 'רמב"ן',
    "Radak": 'רד"ק',
    "Malbim": 'מלבי"ם',
    "teshuva": "תשובה",
    "tefilla": "תפילה",
    "Eretz Yisrael": "ארץ ישראל",
    "Yerushalayim": "ירושלים",
    "Bnei Yisrael": "בני ישראל",
    "Am Yisrael": "עם ישראל",
}


def dub_glossary(language: str) -> dict[str, str]:
    """What each term becomes in a language: itself in Spanish, Hebrew script in
    Hebrew."""
    if language == DubLanguage.HEBREW:
        return dict(HEBREW)
    return {term: term for term in KEEP}


class DubError(Exception):
    pass


@dataclass(frozen=True)
class DubResult:
    audio: bytes
    transcript: str


class DubProvider(Protocol):
    name: str

    def dub(
        self,
        audio: bytes,
        target: str,
        glossary: Mapping[str, str],
        voice_of: str,
    ) -> DubResult:
        """Translate the class into `target` in the speaker's own voice."""
        ...


@dataclass
class FakeDubProvider:
    name: str = "fake"
    calls: list[tuple[str, str]] = field(default_factory=list)

    def dub(
        self,
        audio: bytes,
        target: str,
        glossary: Mapping[str, str],
        voice_of: str,
    ) -> DubResult:
        self.calls.append((target, voice_of))
        kept = ", ".join(sorted(glossary)[:3])
        return DubResult(
            audio=b"ID3fake-" + target.encode(), transcript=f"[{target}] {kept}"
        )


def default_dub_provider() -> DubProvider:
    raise DubError(
        "No dubbing provider is wired up yet (D-18). Add one behind DubProvider."
    )


def dub_languages() -> list[str]:
    """DUB_LANGUAGES, in order (Spanish first by default)."""
    wanted = [c.strip() for c in str(settings.DUB_LANGUAGES).split(",") if c.strip()]
    return [c for c in wanted if c in DubLanguage.values]


def has_dub_consent(teacher: Teacher | None, language: str) -> bool:
    return (
        teacher is not None
        and TeacherDubConsent.objects.filter(
            teacher=teacher, language=language, revoked_on__isnull=True
        ).exists()
    )


def dub_recording(
    recording: Recording,
    language: str,
    provider: DubProvider,
    fetch_audio: Callable[[Recording], bytes],
) -> Dub:
    """Make (or remake) a draft dub of a recording."""
    if language not in dub_languages():
        raise DubError(f"{language} is not one of DUB_LANGUAGES")
    teacher = recording.teacher
    if not has_dub_consent(teacher, language):
        raise DubError("The teacher has not signed consent for this language (D-22).")
    existing = Dub.objects.filter(source=recording, language=language).first()
    if existing and existing.status == Dub.Status.PUBLISHED:
        raise DubError("Already published; withdraw it first to remake it.")
    result = provider.dub(
        fetch_audio(recording), language, dub_glossary(language), str(teacher)
    )
    with transaction.atomic():
        dub = existing or Dub(source=recording, language=language)
        dub.provider = provider.name
        dub.status = Dub.Status.DRAFT
        dub.reviewed_by = ""
        dub.reviewed_at = None
        dub.transcript = result.transcript
        dub.save()
        dub.audio.save("dub.mp3", ContentFile(result.audio), save=True)
    return dub


def mark_dub_reviewed(
    dub: Dub, reviewer: str, now: datetime.datetime | None = None
) -> None:
    reviewer = reviewer.strip()
    if not reviewer:
        raise DubError("Say who reviewed it.")
    if dub.status == Dub.Status.WITHDRAWN:
        raise DubError("Withdrawn dubs can't be reviewed.")
    dub.status = Dub.Status.REVIEWED
    dub.reviewed_by = reviewer[:120]
    dub.reviewed_at = now or timezone.now()
    dub.save(update_fields=["status", "reviewed_by", "reviewed_at"])


def publish_dub(dub: Dub) -> None:
    if dub.status != Dub.Status.REVIEWED or not dub.reviewed_by:
        raise DubError("Only a reviewed dub can be published.")
    if not has_dub_consent(dub.source.teacher, dub.language):
        raise DubError("The teacher's consent is missing or revoked.")
    dub.status = Dub.Status.PUBLISHED
    dub.save(update_fields=["status"])


def withdraw_dub(dub: Dub) -> None:
    dub.status = Dub.Status.WITHDRAWN
    dub.save(update_fields=["status"])


def revoke_dub_consent(teacher: Teacher, language: str, on: datetime.date) -> int:
    """Revoke a teacher's consent and withdraw their dubs in that language at
    once. Returns how many dubs were withdrawn."""
    TeacherDubConsent.objects.filter(teacher=teacher, language=language).update(
        revoked_on=on
    )
    return (
        Dub.objects.filter(source__teacher=teacher, language=language)
        .exclude(status=Dub.Status.WITHDRAWN)
        .update(status=Dub.Status.WITHDRAWN)
    )


@dataclass(frozen=True)
class DubView:
    """A published dub as the Listen rail shows it."""

    language: str
    label: str  # in its own language: "Español", "עברית"
    label_en: str  # "Spanish", "Hebrew"
    reviewed_by: str
    src: str

    @property
    def rtl(self) -> bool:
        return self.language == DubLanguage.HEBREW


ENGLISH_NAMES = {DubLanguage.SPANISH: "Spanish", DubLanguage.HEBREW: "Hebrew"}


def published_dubs(recording_ids: list[int]) -> dict[int, list[DubView]]:
    """The published dubs of these recordings, in DUB_LANGUAGES order (Spanish
    first), only where the teacher's consent still stands."""
    order = {code: i for i, code in enumerate(dub_languages())}
    found: dict[int, list[DubView]] = {}
    dubs = (
        Dub.objects.filter(
            source_id__in=recording_ids,
            status=Dub.Status.PUBLISHED,
            language__in=list(order),
        )
        .exclude(reviewed_by="")
        .exclude(audio="")
        .select_related("source__teacher")
    )
    for dub in sorted(dubs, key=lambda d: order[d.language]):
        if not has_dub_consent(dub.source.teacher, dub.language):
            continue
        found.setdefault(dub.source_id, []).append(
            DubView(
                language=dub.language,
                label=DubLanguage(dub.language).label,
                label_en=ENGLISH_NAMES.get(DubLanguage(dub.language), dub.language),
                reviewed_by=dub.reviewed_by,
                src=dub.audio.url,
            )
        )
    return found
