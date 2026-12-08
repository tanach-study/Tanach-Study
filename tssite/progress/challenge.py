"""'Take the challenge' (spec 74, J32b): levels by section, badges awarded once,
and family or class challenges through the spec 72 groups.

Levels are `ChallengeLevel` rows (seeded by `seed_challenge_levels` from
`DEFAULT_LEVELS`): Torah, Haftara and Tehillim first, as the tracker asks. A
level is passed by enough reading-practice attempts at or above a score in its
section. Badges are rules over the learner's attempts; `award_badges` gives each
one at most once (a unique constraint backs it up). A group's challenge is its
members' practice this week; it is ranked only if the group opted in to a
leaderboard (D-21), and hidden members are never shown or counted.

Off until CHALLENGE_ENABLED (decision D-20, with reading practice).
"""

import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from django.contrib.auth.models import User
from django.db.models import QuerySet
from django.db.models.functions import TruncDate

from tssite.library.api import BOOKS
from tssite.progress.groups import Role, _name
from tssite.progress.practice_models import Badge, ChallengeLevel, ReadingAttempt
from tssite.progress.streaks import sunday_of
from tssite.progress.together import LearningGroup

TORAH = {b.key for b in BOOKS if b.file == "torah"}
NEVIIM = {b.key for b in BOOKS if b.scope == "neviim"}


def section_of(sefer: str) -> str:
    if sefer in TORAH:
        return "torah"
    if sefer == "tehillim":
        return "tehillim"
    if sefer in NEVIIM:
        return "haftara"
    return "other"


@dataclass(frozen=True)
class LevelSeed:
    slug: str
    title: str
    title_he: str
    section: str  # torah, haftara, tehillim or any
    attempts: int
    min_score: int


DEFAULT_LEVELS: tuple[LevelSeed, ...] = (
    LevelSeed("first-steps", "First steps", "צעד ראשון", "any", 1, 0),
    LevelSeed("torah-reader", "Torah reader", "קורא בתורה", "torah", 3, 70),
    LevelSeed("haftara-reader", "Haftara reader", "מפטיר", "haftara", 3, 70),
    LevelSeed("tehillim-singer", "Tehillim singer", "נעים זמירות", "tehillim", 5, 70),
    LevelSeed("baal-koreh", "Ba'al koreh", "בעל קורא", "torah", 10, 85),
)


def seed_levels() -> int:
    """Create the default levels that are missing (existing rows are kept, so an
    admin can retitle them). Returns how many were created."""
    created = 0
    for sequence, seed in enumerate(DEFAULT_LEVELS, start=1):
        _level, new = ChallengeLevel.objects.get_or_create(
            slug=seed.slug,
            defaults={
                "title": seed.title,
                "title_he": seed.title_he,
                "sequence": sequence,
                "requirements": {
                    "section": seed.section,
                    "attempts": seed.attempts,
                    "min_score": seed.min_score,
                },
            },
        )
        created += int(new)
    return created


def _attempts(user: User) -> QuerySet[ReadingAttempt]:
    return ReadingAttempt.objects.filter(user=user, score__isnull=False).select_related(
        "book"
    )


def _count(attempts: Sequence[ReadingAttempt], section: str, min_score: int) -> int:
    return sum(
        1
        for a in attempts
        if (a.score or 0) >= min_score
        and (section == "any" or section_of(a.book.slug) == section)
    )


def _int(value: object, default: int) -> int:
    return value if isinstance(value, int) else default


@dataclass(frozen=True)
class LevelProgress:
    slug: str
    title: str
    title_he: str
    section: str
    done: int
    needed: int
    min_score: int

    @property
    def passed(self) -> bool:
        return self.done >= self.needed

    @property
    def percent(self) -> int:
        return min(100, self.done * 100 // self.needed) if self.needed else 100


def levels_for(user: User) -> list[LevelProgress]:
    attempts = list(_attempts(user))
    rows: list[LevelProgress] = []
    for level in ChallengeLevel.objects.all():
        needs = level.requirements if isinstance(level.requirements, dict) else {}
        section = str(needs.get("section", "any"))
        min_score = _int(needs.get("min_score"), 0)
        rows.append(
            LevelProgress(
                slug=level.slug,
                title=level.title,
                title_he=level.title_he,
                section=section,
                done=_count(attempts, section, min_score),
                needed=max(1, _int(needs.get("attempts"), 1)),
                min_score=min_score,
            )
        )
    return rows


@dataclass(frozen=True)
class BadgeRule:
    slug: str
    title: str
    why: str
    earned: Callable[[Sequence[ReadingAttempt]], bool]


def _days(attempts: Sequence[ReadingAttempt]) -> int:
    return len({a.created_at.date() for a in attempts})


BADGES: tuple[BadgeRule, ...] = (
    BadgeRule("first-reading", "First reading", "Your first try", lambda a: bool(a)),
    BadgeRule(
        "first-aliyah",
        "First aliyah",
        "Three pesukim of Torah or more in one go",
        lambda a: any(
            section_of(x.book.slug) == "torah" and x.verse_end - x.verse_start >= 2
            for x in a
        ),
    ),
    BadgeRule(
        "sweet-voice",
        "Sweet voice",
        "A score of 90 or more",
        lambda a: any((x.score or 0) >= 90 for x in a),
    ),
    BadgeRule(
        "five-days",
        "Five days of practice",
        "Practised on five different days",
        lambda a: _days(a) >= 5,
    ),
)
BADGE_TITLES = {rule.slug: rule.title for rule in BADGES}


def award_badges(user: User) -> list[str]:
    """Give the badges (and level badges) the learner has newly earned; each
    slug at most once. Returns the titles of the new ones."""
    attempts = list(_attempts(user))
    have = set(Badge.objects.filter(user=user).values_list("slug", flat=True))
    new: list[tuple[str, str]] = [
        (rule.slug, rule.title)
        for rule in BADGES
        if rule.slug not in have and rule.earned(attempts)
    ]
    new += [
        (f"level-{level.slug}", level.title)
        for level in levels_for(user)
        if level.passed and f"level-{level.slug}" not in have
    ]
    Badge.objects.bulk_create(
        [Badge(user=user, slug=slug) for slug, _title in new], ignore_conflicts=True
    )
    return [title for _slug, title in new]


@dataclass(frozen=True)
class EarnedBadge:
    slug: str
    title: str
    earned_at: datetime.datetime


def badges_of(user: User) -> list[EarnedBadge]:
    titles = dict(BADGE_TITLES)
    titles.update({f"level-{lv.slug}": lv.title for lv in ChallengeLevel.objects.all()})
    return [
        EarnedBadge(b.slug, titles.get(b.slug, b.slug), b.earned_at)
        for b in Badge.objects.filter(user=user)
    ]


@dataclass(frozen=True)
class ChallengeRow:
    name: str
    tries: int
    badges: int
    is_me: bool
    rank: int | None


@dataclass(frozen=True)
class GroupChallenge:
    group: LearningGroup
    rows: list[ChallengeRow]
    hidden: int
    ranked: bool


def group_challenge(
    group: LearningGroup, viewer: User, today: datetime.date
) -> GroupChallenge:
    """The members' reading practice this week (adults with accounts; children
    in family mode have none). Ranked only when the group opted in."""
    sunday = sunday_of(today)
    rows: list[ChallengeRow] = []
    hidden = 0
    for member in group.members.select_related("user").exclude(role=Role.CHILD):
        is_me = member.user_id == viewer.pk
        if member.hide_progress and not is_me:
            hidden += 1
            continue
        tries = (
            ReadingAttempt.objects.filter(user=member.user)
            .annotate(day=TruncDate("created_at"))
            .filter(day__gte=sunday)
            .count()
        )
        rows.append(
            ChallengeRow(
                name=_name(member),
                tries=tries,
                badges=Badge.objects.filter(user=member.user).count(),
                is_me=is_me,
                rank=None,
            )
        )
    ranked = group.leaderboard_opt_in
    if ranked:
        ordered = sorted(
            (r for r in rows if not (r.is_me and _hidden(group, viewer))),
            key=lambda r: (-r.tries, r.name),
        )
        ranks: dict[str, int] = {}
        previous: int | None = None
        rank = 0
        for position, row in enumerate(ordered, start=1):
            if row.tries != previous:
                rank, previous = position, row.tries
            ranks[row.name] = rank
        rows = [
            ChallengeRow(r.name, r.tries, r.badges, r.is_me, ranks.get(r.name))
            for r in sorted(rows, key=lambda r: (ranks.get(r.name, 10**6), r.name))
        ]
    return GroupChallenge(group=group, rows=rows, hidden=hidden, ranked=ranked)


def _hidden(group: LearningGroup, user: User) -> bool:
    return group.members.filter(user=user, hide_progress=True).exists()
