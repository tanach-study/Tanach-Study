import datetime
import uuid

from django.contrib.syndication.views import Feed
from django.http import HttpRequest
from django.shortcuts import get_object_or_404

from tssite.catalog.api import Lesson, lessons_by_id
from tssite.schedules.api import DayKind, Schedule, local_today, schedule_day, track_of

ScheduleItem = tuple[datetime.date, Lesson]

# A featured schedule's feed: its classes of the last month, newest last
FEATURED_DAYS_BACK = 30


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def featured_items(schedule: Schedule) -> list[ScheduleItem]:
    """Each learning day's first recording of every step, for the last month."""
    track = track_of(schedule.track)
    units = None if track.calendar_driven else track.units()
    pauses = list(schedule.schedulepause_set.all())
    today = local_today(schedule.timezone, _now())
    picked: list[tuple[datetime.date, int]] = []
    for n in range(FEATURED_DAYS_BACK, -1, -1):
        day = today - datetime.timedelta(days=n)
        plan = schedule_day(schedule, day, pauses, units, schedule.calendar)
        if plan.kind == DayKind.LEARN:
            picked += [(day, s.recording_ids[0]) for s in plan.steps if s.recording_ids]
    by_id = lessons_by_id(i for _day, i in picked)
    return [(day, by_id[i]) for day, i in picked if i in by_id]


class ScheduleFeed(Feed[ScheduleItem, Schedule]):
    # not the site language: the feed is the same whatever language is active
    language = "en-us"

    def get_object(
        self,
        request: HttpRequest,
        schedule_id: uuid.UUID | None = None,
        slug: str | None = None,
    ) -> Schedule:
        # Only public schedules have a feed; a learner's own is private
        if slug is not None:
            return get_object_or_404(
                Schedule.objects.public().exclude(slug=""), slug=slug
            )
        return get_object_or_404(Schedule.objects.public(), id=schedule_id)

    def title(self, obj: Schedule) -> str:
        return f"Tanach Study: {obj.name}"

    def link(self, obj: Schedule) -> str:
        return f"feeds/rss/schedules/{obj.id}"

    def description(self, obj: Schedule) -> str:
        return f"Tanach Study generated feed for the schedule {obj.name}. Tanach Study is an initiative to promote the independent study of the books of Tanach (Torah, Neviim and Ketuvim). Tanach Study hopes to broaden Torah learning, to increase knowledge of our Jewish history, heighten our Yirat Shamayim, Ahavat Hashem, and strengthen our personal as well as our national identity."

    def items(self, obj: Schedule) -> list[ScheduleItem]:
        if obj.is_featured:
            return featured_items(obj)
        return obj.get_classes()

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
            raise Exception(f"unsupported division {tup[0]}")

        if class_title != "":
            return f'<b>{class_title}</b><br />{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'
        return f'{description}<br /><audio controls=""><source src="https://cdn.tanachstudy.com/{item.audio}"></audio>'

    def item_link(self, tup: ScheduleItem) -> str:
        host = "https://tanachstudy.com"
        return f"{host}{tup[1].get_location()}"

    def item_enclosure_url(self, item: ScheduleItem) -> str:
        return f"https://cdn.tanachstudy.com/{item[1].audio}"

    def item_enclosure_length(self, item: ScheduleItem) -> int:
        # The size the last `check_media` found; 0 until then.
        return item[1].audio_bytes or 0

    item_enclosure_mime_type = "audio/mpeg"
