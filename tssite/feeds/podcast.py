"""Podcast feeds for the three programs that used to be served by Blogger blogs.

Mishna Study, Parasha Study and Parasha Study Plus each list every dated recording in
the database that has audio, newest first. The audio is on the CDN. The feeds
replace `feeds.feedburner.com/MishnaStudy`, `/ParashaStudy` and `/parashaplusstudy`:
point each FeedBurner source at its feed here.
"""

import datetime
from typing import ClassVar

from django.contrib.syndication.views import Feed
from django.db.models import QuerySet

from tssite.catalog.api import Lesson, catalog, lessons
from tssite.core.files import cdn_url
from tssite.feeds.covers import COVERS
from tssite.feeds.itunes import iTunesFeed
from tssite.media.api import Recording

SITE = "https://www.tanachstudy.com"

# Each podcast's channel description (`<description>` and `<itunes:summary>`): the
# site's tagline, then a line about the program.
TAGLINE = "Word by word. Pasuk by pasuk. מאל״ף ועד תי״ו."
CLOSING = "Free, as always, at tanachstudy.com."

TANACH_DESCRIPTION = (
    f"{TAGLINE} An in-depth study of every pasuk in every sefer of Tanach, "
    f"focused on the peshat of the text. {CLOSING}"
)
PARASHA_DESCRIPTION = (
    f"{TAGLINE} A study of the whole parasha each week, from the text up: its "
    f"context, structure and themes. {CLOSING}"
)
PARASHA_PLUS_DESCRIPTION = (
    f"{TAGLINE} Fresh ideas on the weekly parasha, each track a different approach "
    f"to the text. {CLOSING}"
)
MISHNA_DESCRIPTION = (
    f"{TAGLINE} A daily study of the Mishna, based on the commentary of the Rambam. "
    f"{CLOSING}"
)


class PodcastFeed(Feed[Lesson, None]):
    """Base for one program's podcast: set the class attributes below."""

    feed_type = iTunesFeed
    language = "en-us"

    # Which recordings, and what to call the feed and its items.
    division: ClassVar[str]
    slug: ClassVar[str]

    # The `itunes:owner` email, which Apple Podcasts Connect uses to verify the owner.
    author_email = "info@tanachstudy.com"

    def feed_extra_kwargs(self, obj: None) -> dict[str, object]:
        return {
            "itunes_image_url": cdn_url(COVERS[self.slug]),
            "itunes_explicit": False,
            "itunes_categories": (("Religion & Spirituality", "Judaism"),),
        }

    def items(self) -> list[Lesson]:
        recordings: QuerySet[Recording] = (
            catalog.where(catalog.recordings(), division=self.division)
            .exclude(audio__isnull=True)
            .exclude(audio="")
            # A podcast item needs a pubDate, and many older recordings have no date.
            .exclude(date__isnull=True)
            .order_by("-date", "-id")
        )
        return lessons(recordings)

    def item_title(self, item: Lesson) -> str:
        return str(item)

    def item_description(self, item: Lesson) -> str:
        lines = [str(item)]
        if item.teacher:
            lines.append(f"Taught by {item.teacher}")
        for sponsor in (
            item.division_sponsor,
            item.segment_sponsor,
            item.section_sponsor,
            item.unit_sponsor,
        ):
            if sponsor:
                lines.append(sponsor)
        return "<br />".join(lines)

    def item_link(self, item: Lesson) -> str:
        return f"{SITE}{item.get_location()}"

    def item_guid(self, item: Lesson) -> str:
        # Stable for a recording's life, and not a URL a browser could open.
        return f"urn:tanachstudy:{self.slug}:{item.id}"

    item_guid_is_permalink = False

    def item_pubdate(self, item: Lesson) -> datetime.datetime | None:
        return item.date

    def item_author_name(self, item: Lesson) -> str:
        return str(item.teacher) if item.teacher else self.author_name

    def item_enclosure_url(self, item: Lesson) -> str:
        return cdn_url(item.audio.name)

    def item_enclosure_length(self, item: Lesson) -> int:
        # The database does not know the file size; players read it themselves
        # (the Blogger feeds said 0 as well).
        return 0

    item_enclosure_mime_type = "audio/mpeg"

    author_name: str


class MishnaPodcastFeed(PodcastFeed):
    division = "mishna"
    slug = "mishna-study"
    title = "Mishna Study"
    subtitle = "Mishna Study"
    link = f"{SITE}/mishna-study/"
    description = MISHNA_DESCRIPTION
    author_name = "Mishna Study"


class ParashaPodcastFeed(PodcastFeed):
    division = "torah"
    slug = "parasha-study"
    title = "Parasha Study"
    subtitle = "Parasha Study"
    link = f"{SITE}/parasha-study/"
    description = PARASHA_DESCRIPTION
    author_name = "Parasha Study"


class ParashaPlusPodcastFeed(PodcastFeed):
    division = "parasha"
    slug = "parasha-plus-study"
    title = "Parasha Study Plus"
    subtitle = "Parasha Study Plus"
    link = f"{SITE}/parasha-plus-study/"
    description = PARASHA_PLUS_DESCRIPTION
    author_name = "Parasha Study Plus"
