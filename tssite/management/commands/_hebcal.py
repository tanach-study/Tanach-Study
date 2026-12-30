"""Reading Hebcal (hebcal.com, CC BY 4.0) when the data files are generated.

Only the `generate_*` commands call this (it lives beside them; the leading
underscore keeps Django from listing it as a command); the site never calls Hebcal
while it runs. The network is reached through a `Fetcher`, so tests use a fake one.
"""

import datetime
import json
import time
from collections.abc import Iterator
from typing import Protocol

import urllib3

USER_AGENT = "TanachStudy-data/1.0 (+https://tanachstudy.com)"
# Hebcal answers at most about six months per leyning request
WINDOW_DAYS = 180
CREDIT = "Parasha and haftara data: Hebcal.com (CC BY 4.0)"

type JsonValue = (
    str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
)
type JsonObject = dict[str, JsonValue]


class Fetcher(Protocol):
    def get_json(self, url: str) -> JsonObject: ...


class Urllib3Fetcher:
    def __init__(self, pause: float = 1.0) -> None:
        self._pool = urllib3.PoolManager(headers={"User-Agent": USER_AGENT})
        self._pause = pause

    def get_json(self, url: str) -> JsonObject:
        time.sleep(self._pause)  # polite: one request a second
        response = self._pool.request("GET", url, timeout=30.0)
        if response.status != 200:
            raise OSError(f"{url}: HTTP {response.status}")
        data = json.loads(response.data)
        if not isinstance(data, dict):
            raise OSError(f"{url}: not a JSON object")
        return data


def default_fetcher() -> Fetcher:
    """The fetcher the commands use (tests patch this)."""
    return Urllib3Fetcher()


def windows(
    first: datetime.date, last: datetime.date, days: int = WINDOW_DAYS
) -> Iterator[tuple[datetime.date, datetime.date]]:
    start = first
    while start <= last:
        end = min(last, start + datetime.timedelta(days=days - 1))
        yield start, end
        start = end + datetime.timedelta(days=1)


def leyning_url(start: datetime.date, end: datetime.date, israel: bool) -> str:
    return (
        "https://www.hebcal.com/leyning?cfg=json"
        f"&start={start.isoformat()}&end={end.isoformat()}&i={'on' if israel else 'off'}"
    )


def myomi_url(start: datetime.date, end: datetime.date) -> str:
    return (
        "https://www.hebcal.com/hebcal?v=1&cfg=json&maj=off&min=off&mod=off&nx=off"
        f"&ss=off&mf=off&c=off&s=off&myomi=on&start={start.isoformat()}"
        f"&end={end.isoformat()}"
    )


def daf_yomi_url(start: datetime.date, end: datetime.date) -> str:
    return (
        "https://www.hebcal.com/hebcal?v=1&cfg=json&maj=off&min=off&mod=off&nx=off"
        f"&ss=off&mf=off&c=off&s=off&F=on&start={start.isoformat()}"
        f"&end={end.isoformat()}"
    )
