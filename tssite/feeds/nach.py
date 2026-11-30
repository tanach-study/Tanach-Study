import datetime

from django.contrib.syndication.views import Feed
from django.db.models import Q, QuerySet
from django.utils.feedgenerator import Atom1Feed, SyndicationFeed

from tssite.feeds.itunes import iTunesFeed
from tssite.library.api import Class


class RSSNachFeed(Feed[Class, None]):
    title = "Tanach Study"
    link = "/feeds/rss/tanach-study/"
    description = "Tanach Study is an initiative to promote the independent study of the books of Tanach‎ (Torah, Neviim and Ketuvim) through a web-based platform and weekly class. Our program aims to provide the Jewish community with immediate access to Torah knowledge in the form of a daily e-mail/podcast to complete and understand Neviim and Ketuvim in just 3 years. Tanach Study hopes to broaden Torah learning, to increase knowledge of our Jewish history, heighten our Yirat Shamayim, Ahavat Hashem, and strengthen our personal as well as our national identity."
    author_name = "Tanach Study"
    author_email = "info@tanachstudy.com"

    def items(self) -> QuerySet[Class]:
        return (
            Class.objects.filter(
                Q(division="neviim_rishonim")
                | Q(division="neviim_aharonim")
                | Q(division="tere_assar")
                | Q(division="ketuvim")
            )
            .order_by(
                "division_sequence",
                "section_sequence",
                "unit_sequence",
                "part_sequence",
            )
            .order_by("date")
        )

    def item_title(self, item: Class) -> str:
        return str(item)

    def item_pubdate(self, item: Class) -> datetime.datetime | None:
        return item.date

    def item_author_name(self, item: Class) -> str:
        return item.teacher.__str__()

    def item_description(self, item: Class) -> str:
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

        if class_title != "":
            return f'<b>{class_title}</b><br />{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'
        return f'{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'

    def item_link(self, item: Class) -> str:
        host = "https://tanachstudy.com"
        return f"{host}{item.get_location()}"

    def item_enclosure_length(self, item: Class) -> int:
        # TODO(joey): figure out how to set this properly
        return 0

    def item_enclosure_url(self, item: Class) -> str:
        return "https://cdn.tanachstudy.com/" + str(item.audio)

    def item_enclosure_mime_type(self, item: Class) -> str:
        return "audio/mp3"


class AtomNachFeed(RSSNachFeed):
    feed_type: type[SyndicationFeed] = Atom1Feed
    subtitle = RSSNachFeed.title
    link = "/feeds/atom/tanach-study"


class PodcastNachFeed(AtomNachFeed):
    link = "/feeds/podcast/tanach-study"
    feed_type = iTunesFeed

    def feed_extra_kwargs(self, obj: None) -> dict[str, object]:
        return {
            "itunes_image_url": "https://cdn.tanachstudy.com/assets/images/ts-podcast.jpg",
            "itunes_explicit": False,
            "itunes_categories": (("Religion & Spirituality", "Judaism"), "Education"),
        }
