import datetime

from django.contrib.syndication.views import Feed
from django.utils.feedgenerator import Atom1Feed

from tssite.catalog.api import (
    LISTING_ORDERING,
    Lesson,
    TalmudLesson,
    lessons,
    talmud_lessons,
    talmud_recordings,
    with_nodes,
    without_placeholders,
)
from tssite.feeds.about import about_html
from tssite.media.api import Recording

AllItem = tuple[str, Lesson | TalmudLesson]

# The corpora in the order the feed lists them (by their old division number).
CORPORA = (
    "torah",
    "parasha",
    "neviim_rishonim",
    "neviim_aharonim",
    "tere_assar",
    "ketuvim",
    "mishna",
)


class RSSAllFeed(Feed[AllItem, None]):
    title = "Tanach Study Daily Updates"
    link = "/feeds/rss/all"
    description = "Description of Tanach Study Daily Updates"

    def items(self) -> list[AllItem]:
        items: list[AllItem] = []
        for corpus in CORPORA:
            recordings = (
                without_placeholders(with_nodes(Recording.objects.all()))
                .exclude(date__isnull=True)
                .filter(
                    part__unit__book__group__corpus__key=corpus,
                    date__lte=datetime.datetime.now(),
                )
                .order_by(*LISTING_ORDERING)
            )
            items.extend(
                (lesson.division, lesson) for lesson in lessons(recordings[:500])
            )

        talmud = talmud_recordings(include_tests=True).order_by(
            "-date", "-teacher_id", "id"
        )
        items.extend(("talmud", lesson) for lesson in talmud_lessons(talmud[:500]))
        return items

    def item_title(self, item: AllItem) -> str:
        return str(item[1])

    def item_pubdate(self, item: AllItem) -> datetime.datetime | None:
        return item[1].date

    def item_author_name(self, item: AllItem) -> str:
        return item[1].teacher.__str__()

    def item_description(self, tup: AllItem) -> str:
        description = ""
        item = tup[1]
        # title = str(item)
        # teacher = str(item.teacher)
        class_title: str | None = ""
        if isinstance(item, TalmudLesson):
            seder = item.seder.title()
            masechet = item.masechet.title()
            # link = item.get_location()
            seder_sponsor = "" if not item.seder_sponsor else item.seder_sponsor
            masechet_sponsor = (
                "" if not item.masechet_sponsor else item.masechet_sponsor
            )
            daf_sponsor = "" if not item.daf_sponsor else item.daf_sponsor
            description = f"Seder {seder}"

            if seder_sponsor:
                description = f"{description}<br />{seder_sponsor}"
            description = f"{description}<br />Masechet {masechet}"

            if masechet_sponsor:
                description = f"{description}<br />{masechet_sponsor}"

            description = f"{description}<br />Daf {item.daf}"
            if daf_sponsor:
                description = f"{description}<br />{daf_sponsor}"

        elif not isinstance(item, Lesson):
            raise Exception(f"unsupported division {tup[0]}")

        elif tup[0] == "parasha":
            description = f"Sefer {item.section_title}"
            if item.section_sponsor:
                description = f"{description}<br />{item.section_sponsor}"

            description = f"{description}<br />Parashat {item.unit_title}"
            if item.unit_sponsor:
                description = f"{description}<br />{item.unit_sponsor}"

        elif tup[0] == "torah":
            class_title = item.part_title
            description = f"Sefer {item.section_title}"
            if item.section_sponsor:
                description = f"{description}<br />{item.section_sponsor}"

            description = f"{description}<br />Parashat {item.unit_title}"
            if item.unit_sponsor:
                description = f"{description}<br />{item.unit_sponsor}"

        elif (
            tup[0] == "neviim_rishonim"
            or tup[0] == "neviim_aharonim"
            or tup[0] == "tere_assar"
            or tup[0] == "ketuvim"
        ):
            class_title = item.unit_title
            description = f"Sefer {item.section_title}"
            if item.section_sponsor:
                description = f"{description}<br />{item.section_sponsor}"

            description = f"{description}<br />Perek {item.unit}"
            if item.unit_sponsor:
                description = f"{description}<br />{item.unit_sponsor}"

        elif tup[0] == "mishna":
            class_title = item.part_title
            description = 'In Loving Memory of Mr. Ovadia Buddy Sutton A"H<br />'
            description = f"{description}<br />Seder {item.segment_title}"
            if item.segment_sponsor:
                description = f"{description}<br />{item.segment_sponsor}"

            description = f"{description}<br />Masechet {item.section_title}"
            if item.section_sponsor:
                description = f"{description}<br />{item.section_sponsor}"

            description = f"{description}<br />Perek {item.unit}"
            if item.unit_sponsor:
                description = f"{description}<br />{item.unit_sponsor}"

        else:
            raise Exception(f"unsupported division {tup[0]}")

        about = about_html(item.description)
        about = f"{about}<br />" if about else ""
        if class_title != "":
            return f'<b>{class_title}</b><br />{description}<br />{about}<audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'
        return f'{description}<br />{about}<audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'

    def item_link(self, tup: AllItem) -> str:
        host = "https://tanachstudy.com"
        return f"{host}{tup[1].get_location()}"

    def item_enclosure_url(self, item: AllItem) -> str:
        return f"https://cdn.tanachstudy.com/{item[1].audio}"

    def item_enclosure_length(self, item: AllItem) -> int:
        # The size the last `check_media` found; 0 until then.
        return item[1].audio_bytes or 0

    item_enclosure_mime_type = "audio/mpeg"


class AtomAllFeed(RSSAllFeed):
    feed_type = Atom1Feed
    subtitle = RSSAllFeed.description
    link = "/feeds/atom/all"
