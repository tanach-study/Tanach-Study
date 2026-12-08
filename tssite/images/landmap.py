"""A small schematic map of the Land of Israel, drawn as SVG with no outside data,
no tile server and no script (spec 44): the coast, the Kinneret, the Jordan and
the Dead Sea as lines, and a numbered dot for each place with a position.

The outline is hand-placed from approximate coordinates (a few dozen points); it is
there to orient the reader, not to survey. Positions come from OpenBible.info
(CC BY 4.0), which is credited under every map.
"""

import math
from dataclasses import dataclass, field

from tssite.images.models import Place

SCALE = 100.0  # drawing units per degree of latitude
PAD = 0.25  # degrees of space around the dots
HOME = (34.15, 29.9, 36.35, 33.45)  # lon min, lat min, lon max, lat max: the Land
MAX_WIDTH_DEGREES = 40.0

Point = tuple[float, float]  # (lon, lat)

COAST: list[Point] = [
    (35.10, 33.09), (35.10, 32.95), (35.07, 32.92), (35.00, 32.83), (34.96, 32.82),
    (34.93, 32.70), (34.88, 32.50), (34.85, 32.33), (34.77, 32.07), (34.74, 31.95),
    (34.64, 31.80), (34.55, 31.66), (34.45, 31.50), (34.25, 31.30), (33.95, 31.20),
    (33.80, 31.13),
]  # fmt: skip
KINNERET: list[Point] = [
    (35.55, 32.88), (35.64, 32.86), (35.65, 32.78), (35.58, 32.70), (35.54, 32.74),
    (35.52, 32.82),
]  # fmt: skip
DEAD_SEA: list[Point] = [
    (35.52, 31.76), (35.45, 31.75), (35.38, 31.55), (35.40, 31.35), (35.45, 31.15),
    (35.47, 31.05), (35.52, 31.15), (35.55, 31.40), (35.52, 31.60),
]  # fmt: skip
JORDAN: list[Point] = [
    (35.65, 33.25), (35.60, 33.05), (35.62, 32.90), (35.57, 32.69), (35.55, 32.50),
    (35.53, 32.20), (35.54, 31.95), (35.53, 31.76),
]  # fmt: skip


@dataclass(frozen=True)
class Shape:
    kind: str  # "sea", "lake", "river", "coast"
    d: str


@dataclass(frozen=True)
class Dot:
    number: int
    x: float
    y: float
    name: str


@dataclass
class MapGeometry:
    view_box: str
    width: int
    height: int
    shapes: list[Shape] = field(default_factory=list)
    dots: list[Dot] = field(default_factory=list)
    dot_r: float = 5.0


def _project(lon: float, lat: float, lon0: float, lat1: float) -> Point:
    return (
        round((lon - lon0) * math.cos(math.radians(32.0)) * SCALE, 1),
        round((lat1 - lat) * SCALE, 1),
    )


def build_map(places: list[Place]) -> MapGeometry:
    """Geometry for the places that have a position (numbered in the given order)."""
    positioned = [
        (p.name_en, p.lon, p.lat)
        for p in places
        if p.lat is not None and p.lon is not None
    ]
    lon_min, lat_min, lon_max, lat_max = HOME
    lons = [lon for _, lon, _ in positioned]
    lats = [lat for _, _, lat in positioned]
    if lons and lats:
        inside = (
            min(lons) >= lon_min and max(lons) <= lon_max
            and min(lats) >= lat_min and max(lats) <= lat_max
        )  # fmt: skip
        if not inside:
            lon_min, lon_max = (
                min(lon_min, min(lons) - PAD),
                max(lon_max, max(lons) + PAD),
            )
            lat_min, lat_max = (
                min(lat_min, min(lats) - PAD),
                max(lat_max, max(lats) + PAD),
            )
            if lon_max - lon_min > MAX_WIDTH_DEGREES:
                lon_min, lon_max = min(lons) - PAD, max(lons) + PAD
                lat_min, lat_max = min(lats) - PAD, max(lats) + PAD

    def at(point: Point) -> Point:
        return _project(point[0], point[1], lon_min, lat_max)

    def path(points: list[Point], *, close: bool = False) -> str:
        parts = [
            f"{'M' if i == 0 else 'L'}{x} {y}"
            for i, (x, y) in enumerate(map(at, points))
        ]
        return " ".join(parts) + (" Z" if close else "")

    width = round((lon_max - lon_min) * math.cos(math.radians(32.0)) * SCALE)
    height = round((lat_max - lat_min) * SCALE)
    sea = [(lon_min - 5, lat_max + 5), *COAST, (lon_min - 5, lat_min - 5)]
    geometry = MapGeometry(
        view_box=f"0 0 {width} {height}",
        width=width,
        height=height,
        dot_r=round(max(5.0, max(width, height) / 75), 1),
    )
    geometry.shapes = [
        Shape("sea", path(sea, close=True)),
        Shape("coast", path(COAST)),
        Shape("lake", path(KINNERET, close=True)),
        Shape("lake", path(DEAD_SEA, close=True)),
        Shape("river", path(JORDAN)),
    ]
    for number, (name, lon, lat) in enumerate(positioned, start=1):
        x, y = at((lon, lat))
        geometry.dots.append(Dot(number, x, y, name))
    return geometry
