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
from tssite.feeds.about import about_html
from tssite.feeds.itunes import iTunesFeed
from tssite.feeds.podcasting import extras_for, item_kwargs, note_html
from tssite.media.api import MediaStatus, Recording
from tssite.transcripts.api import FeedExtras

SITE = "https://www.tanachstudy.com"

MISHNA_DESCRIPTION = (
    "Our mission is to create a platform that provides an accessible and "
    "comprehensive Mishna study based off of the commentary of HaRambam. We seek "
    "to generate an experience where students can become intimately familiar with "
    "the text and framework of the Mishna. This program will allow students to "
    "engage in an introductory in-depth (iyun) study of the Mishna, to understand "
    "its emergent laws, and to properly contextualize Torah Shebe’al Peh. This "
    "study’s objectives are to increase knowledge of our foundations to Jewish "
    "law, to strengthen our sense of awe and love of God, and reinforce our "
    "personal and national Jewish identity."
)

TANACH_DESCRIPTION = (
    "Our mission is to create a platform for all serious students to easily study "
    "the entire Tanach (Torah, Nevi’im and Ketuvim) in a comprehensible fashion. "
    "We seek to generate an experience that allows our members to become "
    "intimately familiar with the text, framework, and storyline of the Tanach. "
    "Our emergent objectives are to increase knowledge of our ancestral Jewish "
    "history, to strengthen our sense of awe and love of God, and reinforce our "
    "personal and national Jewish identity."
)


class PodcastFeed(Feed[Lesson, None]):
    """Base for one program's podcast: set the class attributes below."""

    feed_type = iTunesFeed
    language = "en-us"

    # Which recordings, and what to call the feed and its items.
    division: ClassVar[str]
    slug: ClassVar[str]
    image: ClassVar[str]

    # The `itunes:owner` email, which Apple Podcasts Connect uses to verify the owner.
    author_email = "info@tanachstudy.com"

    # Published transcripts, chapters and notes of this request's items (spec
    # 49), filled by `items()`. The feed object is shared, but every request
    # replaces the whole dict with a fresh, equally correct one before the
    # items are written.
    extras: dict[int, FeedExtras] = {}

    def feed_extra_kwargs(self, obj: None) -> dict[str, object]:
        return {
            "itunes_image_url": cdn_url(self.image),
            "itunes_explicit": False,
            "itunes_categories": (("Religion & Spirituality", "Judaism"),),
        }

    def items(self) -> list[Lesson]:
        recordings: QuerySet[Recording] = (
            catalog.where(catalog.recordings(), division=self.division)
            .exclude(audio__isnull=True)
            .exclude(audio="")
            # a file the link check found gone would be a dead episode
            .exclude(media_status=MediaStatus.BROKEN)
            # A podcast item needs a pubDate, and many older recordings have no date.
            .exclude(date__isnull=True)
            .order_by("-date", "-id")
        )
        found = lessons(recordings)
        self.extras = extras_for(found)
        return found

    def item_extra_kwargs(self, item: Lesson) -> dict[str, object]:
        return item_kwargs(self.extras.get(item.id), item.id)

    def item_title(self, item: Lesson) -> str:
        return str(item)

    def item_description(self, item: Lesson) -> str:
        lines = [str(item)]
        about = about_html(item.description)
        if about:
            lines.append(about)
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
        note = note_html(self.extras.get(item.id))
        if note:
            lines.append(note)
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
        # The size `check_media` read from the CDN (Content-Length); 0 only for
        # a recording that has not been checked yet.
        return item.audio_bytes or 0

    item_enclosure_mime_type = "audio/mpeg"

    author_name: str


class MishnaPodcastFeed(PodcastFeed):
    division = "mishna"
    slug = "mishna-study"
    image = "assets/images/ms-podcast.jpg"
    title = "Mishna Study"
    subtitle = "Mishna Study"
    link = f"{SITE}/mishna-study/"
    description = MISHNA_DESCRIPTION
    author_name = "Mishna Study"


class ParashaPodcastFeed(PodcastFeed):
    division = "torah"
    slug = "parasha-study"
    image = "assets/images/ps-podcast.jpg"
    title = "Parasha Study"
    subtitle = "Parasha Study"
    link = f"{SITE}/parasha-study/"
    description = TANACH_DESCRIPTION
    author_name = "Parasha Study"


class ParashaPlusPodcastFeed(PodcastFeed):
    division = "parasha"
    slug = "parasha-plus-study"
    image = "assets/images/psplus-podcast.jpg"
    title = "Parasha Study Plus"
    subtitle = "Parasha Study Plus"
    link = f"{SITE}/parasha-plus-study/"
    description = TANACH_DESCRIPTION
    author_name = "Parasha Study Plus"
