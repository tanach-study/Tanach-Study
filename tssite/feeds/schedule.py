import datetime
import uuid

from django.contrib.syndication.views import Feed
from django.http import HttpRequest

from tssite.catalog.api import Lesson
from tssite.schedules.api import Schedule

ScheduleItem = tuple[datetime.date, Lesson]


class ScheduleFeed(Feed[ScheduleItem, Schedule]):
    def get_object(self, request: HttpRequest, schedule_id: uuid.UUID) -> Schedule:
        return Schedule.objects.get(id=schedule_id)

    def title(self, obj: Schedule) -> str:
        return f"Tanach Study: {obj.name}"

    def link(self, obj: Schedule) -> str:
        return f"feeds/rss/schedules/{obj.id}"

    def description(self, obj: Schedule) -> str:
        return f"Tanach Study generated feed for the schedule {obj.name}. Tanach Study is an initiative to promote the independent study of the books of Tanach (Torah, Neviim and Ketuvim). Tanach Study hopes to broaden Torah learning, to increase knowledge of our Jewish history, heighten our Yirat Shamayim, Ahavat Hashem, and strengthen our personal as well as our national identity."

    def items(self, obj: Schedule) -> list[ScheduleItem]:
        return [
            (day, record) for day, records in obj.get_classes() for record in records
        ]

    def item_title(self, tup: ScheduleItem) -> str:
        return str(tup[1])

    def item_pubdate(self, tup: ScheduleItem) -> datetime.datetime:
        return datetime.datetime(tup[0].year, tup[0].month, tup[0].day)

    def item_author_name(self, tup: ScheduleItem) -> str:
        return tup[1].teacher.__str__()

    def item_description(self, tup: ScheduleItem) -> str:
        description = ""
        item = tup[1]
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
            # A class a learner put in their own schedule can come from any
            # program: name it by its section and unit
            description = f"{item.section_title or item.section} {item.unit}"

        if class_title != "":
            return f'<b>{class_title}</b><br />{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'
        return f'{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'

    def item_link(self, tup: ScheduleItem) -> str:
        host = "https://tanachstudy.com"
        return f"{host}{tup[1].get_location()}"

    def item_enclosure_url(self, item: ScheduleItem) -> str:
        return f"https://cdn.tanachstudy.com/{item[1].audio}"

    item_enclosure_mime_type = "audio/mpeg"
