import datetime

from django.contrib.syndication.views import Feed
from django.utils.feedgenerator import Atom1Feed, SyndicationFeed

from tssite.catalog.api import Lesson, lessons, with_nodes
from tssite.feeds.about import about_html
from tssite.feeds.itunes import iTunesFeed
from tssite.feeds.podcasting import extras_for, item_kwargs, note_html
from tssite.media.api import Recording
from tssite.transcripts.api import FeedExtras


class RSSNachFeed(Feed[Lesson, None]):
    title = "Tanach Study"
    link = "/feeds/rss/tanach-study/"
    description = "Tanach Study is an initiative to promote the independent study of the books of Tanach‎ (Torah, Neviim and Ketuvim) through a web-based platform and weekly class. Our program aims to provide the Jewish community with immediate access to Torah knowledge in the form of a daily e-mail/podcast to complete and understand Neviim and Ketuvim in just 3 years. Tanach Study hopes to broaden Torah learning, to increase knowledge of our Jewish history, heighten our Yirat Shamayim, Ahavat Hashem, and strengthen our personal as well as our national identity."
    author_name = "Tanach Study"
    author_email = "info@tanachstudy.com"

    def items(self) -> list[Lesson]:
        records = with_nodes(Recording.objects.all()).filter(
            part__unit__book__group__corpus__key__in=(
                "neviim_rishonim",
                "neviim_aharonim",
                "tere_assar",
                "ketuvim",
            )
        )
        return lessons(records.order_by("date", "id"))

    def item_title(self, item: Lesson) -> str:
        return str(item)

    def item_pubdate(self, item: Lesson) -> datetime.datetime | None:
        return item.date

    def item_author_name(self, item: Lesson) -> str:
        return item.teacher.__str__()

    def item_description(self, item: Lesson) -> str:
        description = ""
        class_title: str | None = ""
        if item.division_sequence is not None:
            class_title = item.unit_title
            description = f"Sefer {item.section_title}"
            if item.section_sponsor:
                description = f"{description}<br />{item.section_sponsor}"

            description = f"{description}<br />Perek {item.unit}"
            if item.unit_sponsor:
                description = f"{description}<br />{item.unit_sponsor}"
        else:
            raise Exception(f"unsupported division {item.division}")

        about = about_html(item.description)
        about = f"{about}<br />" if about else ""
        if class_title != "":
            return f'<b>{class_title}</b><br />{description}<br />{about}<audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'
        return f'{description}<br />{about}<audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'

    def item_link(self, item: Lesson) -> str:
        host = "https://tanachstudy.com"
        return f"{host}{item.get_location()}"

    def item_enclosure_length(self, item: Lesson) -> int:
        # The size the last `check_media` found; 0 until then.
        return item.audio_bytes or 0

    def item_enclosure_url(self, item: Lesson) -> str:
        return "https://cdn.tanachstudy.com/" + str(item.audio)

    def item_enclosure_mime_type(self, item: Lesson) -> str:
        return "audio/mp3"


class AtomNachFeed(RSSNachFeed):
    feed_type: type[SyndicationFeed] = Atom1Feed
    subtitle = RSSNachFeed.title
    link = "/feeds/atom/tanach-study"


class PodcastNachFeed(AtomNachFeed):
    link = "/feeds/podcast/tanach-study"
    feed_type = iTunesFeed

    # Published transcripts, chapters and notes (spec 49): see PodcastFeed.extras
    extras: dict[int, FeedExtras] = {}

    def items(self) -> list[Lesson]:
        found = super().items()
        self.extras = extras_for(found)
        return found

    def item_extra_kwargs(self, item: Lesson) -> dict[str, object]:
        return item_kwargs(self.extras.get(item.id), item.id)

    def item_description(self, item: Lesson) -> str:
        description = super().item_description(item)
        note = note_html(self.extras.get(item.id))
        return f"{description}<br />{note}" if note else description

    def feed_extra_kwargs(self, obj: None) -> dict[str, object]:
        return {
            "itunes_image_url": "https://cdn.tanachstudy.com/assets/images/ts-podcast.jpg",
            "itunes_explicit": False,
            "itunes_categories": (("Religion & Spirituality", "Judaism"), "Education"),
        }
