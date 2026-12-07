"""Propose picture matches for pesukim (spec 43). Proposals only; nothing publishes.

    manage.py suggest_images --dry-run
    manage.py suggest_images --marble links.json --acai --places
    manage.py suggest_images --ranker mypackage.rankers:make --book shofetim --chapter 6 --limit 40

Needs PICTURE_SUGGESTIONS_ENABLED=1. Suggestions appear in the admin under "Image
suggestions", where staff confirm or reject them in bulk. No AI service is called
unless you name a ranker (a module:function that returns an object with `rank` and
`estimate`; none ships with the site). A ranker run prints its estimated cost first,
stops at --limit calls, and refuses to run when CI is set.
"""

import importlib
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from tssite.images.api import (
    AcaiMatcher,
    AiMatcher,
    MarbleMatcher,
    Matcher,
    PlaceMatcher,
    Ranker,
    propose,
    read_marble_links,
)
from tssite.images.importer import find_book
from tssite.library.api import Book, hebrew_verses

AVERAGE_VERSE_CHARS = 2500  # a verse plus the caption list handed to the ranker


def load_ranker(spec: str) -> Ranker:
    module_name, _, function = spec.partition(":")
    if not module_name or not function:
        raise CommandError("--ranker is module:function")
    try:
        factory = getattr(importlib.import_module(module_name), function)
    except (ImportError, AttributeError) as error:
        raise CommandError(f"Cannot load the ranker {spec!r}: {error}") from error
    ranker: Ranker = factory()
    return ranker


class Command(BaseCommand):
    help = "Propose picture matches for pesukim (suggestions only, nothing publishes)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--marble", type=Path, help="A JSON file of MARBLE links")
        parser.add_argument("--acai", action="store_true", help="Match realia words")
        parser.add_argument("--places", action="store_true", help="Match places")
        parser.add_argument("--ranker", help="module:function of an AI ranker")
        parser.add_argument("--book")
        parser.add_argument("--chapter", type=int)
        parser.add_argument("--limit", type=int, default=0, help="Ranker calls at most")
        parser.add_argument("--dry-run", action="store_true")

    def handle(
        self,
        *,
        marble: Path | None,
        acai: bool,
        places: bool,
        ranker: str | None,
        book: str | None,
        chapter: int | None,
        limit: int,
        dry_run: bool,
        **options: object,
    ) -> None:
        if not settings.PICTURE_SUGGESTIONS_ENABLED:
            raise CommandError(
                "Picture suggestions are off (PICTURE_SUGGESTIONS_ENABLED)."
            )
        chosen: Book | None = None
        if book:
            chosen = find_book(book)
            if chosen is None:
                raise CommandError(f"No book {book!r} in the library.")
        matchers: list[Matcher] = []
        if marble:
            matchers.append(MarbleMatcher(read_marble_links(marble)))
        if acai:
            matchers.append(AcaiMatcher([chosen] if chosen else None))
        if places:
            matchers.append(PlaceMatcher())
        if ranker:
            matchers.append(self.ai_matcher(ranker, chosen, chapter, limit))
        if not matchers:
            raise CommandError(
                "Choose at least one of --marble, --acai, --places, --ranker."
            )
        report = propose(matchers, dry_run=dry_run)
        verb = "Would suggest" if dry_run else "Suggested"
        self.stdout.write(
            f"{verb} {report.created} matches {dict(report.by_method)}; "
            f"{report.already_suggested} already suggested, {report.rejected_before} "
            f"rejected before, {report.already_used} already used."
        )

    def ai_matcher(
        self, ranker_spec: str, book: Book | None, chapter: int | None, limit: int
    ) -> AiMatcher:
        if os.getenv("CI"):
            raise CommandError("The AI ranker never runs in CI.")
        if book is None or chapter is None:
            raise CommandError(
                "--ranker needs --book and --chapter (one perek at a time)."
            )
        if limit < 1:
            raise CommandError("--ranker needs --limit N, the most calls you allow.")
        rank = load_ranker(ranker_spec)
        verses = [
            (book, chapter, n)
            for n in range(1, len(hebrew_verses(book.slug, chapter)) + 1)
        ]
        calls = min(limit, len(verses))
        cost = rank.estimate(calls, AVERAGE_VERSE_CHARS)
        self.stdout.write(
            f"Ranker {rank.name}: up to {calls} calls, estimated ${cost:.2f}."
        )
        return AiMatcher(rank, verses, limit)
