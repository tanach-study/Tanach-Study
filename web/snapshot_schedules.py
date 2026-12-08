"""The public pages of a launch-era schedule, rendered on a fixed day, for the
snapshot test (web/test_tracks.py). `python manage.py shell -c "import
web.snapshot_schedules as s; s.write()"` on the launch code wrote the files in
web/test_data/; the test checks that the code still renders them exactly."""

import contextlib
import datetime
import types
from pathlib import Path
from unittest import mock

from django.test import Client

from tssite.schedules.api import Schedule, SchedulePause
from tssite.testing import make_recording

DATA = Path(__file__).resolve().parent / "test_data"
DAY = datetime.date(2026, 12, 10)
PAGES = {
    "schedule_list.html": "/schedules/",
    "schedule_detail.html": "/schedules/0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0/",
    "schedule_feed.xml": "/feeds/rss/schedule/0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0",
}


class _Day(datetime.date):
    @classmethod
    def today(cls) -> "_Day":
        return cls(DAY.year, DAY.month, DAY.day)


def fixed_clock() -> contextlib.ExitStack:
    clock = types.SimpleNamespace(
        date=_Day,
        timedelta=datetime.timedelta,
        datetime=datetime.datetime,
        UTC=datetime.UTC,
    )
    # The RSS feed asks Schedule.get_classes, which reads the date in
    # tssite.schedules.models; pin it too, or the feed snapshot changes daily.
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch("web.views.schedules.datetime", clock))
    stack.enter_context(mock.patch("tssite.schedules.models.datetime", clock))
    return stack


def make_data() -> None:
    for sefer, title, perakim in [
        ("yehoshua", "Yehoshua", 4),
        ("shoftim", "Shoftim", 3),
    ]:
        for n in range(1, perakim + 1):
            make_recording(
                section=sefer,
                section_title=title,
                unit=str(n),
                audio=f"archives/{sefer}/{n}.mp3",
                date=datetime.datetime(2020, 1, n, tzinfo=datetime.UTC),
            )
    schedule = Schedule.objects.create(
        id="0f1e2d3c4b5a69788796a5b4c3d2e1f0",
        name="Nach Yomi",
        start_date=datetime.date(2026, 12, 1),
    )
    SchedulePause.objects.create(
        schedule=schedule,
        start_date=datetime.date(2026, 12, 3),
        end_date=datetime.date(2026, 12, 4),
    )


def render() -> dict[str, bytes]:
    client = Client()
    with fixed_clock():
        return {name: client.get(path).content for name, path in PAGES.items()}


def write() -> None:  # pragma: no cover - run by hand on the launch code
    from django.db import transaction

    with transaction.atomic():
        make_data()
        for name, content in render().items():
            (DATA / name).write_bytes(content)
        transaction.set_rollback(True)
