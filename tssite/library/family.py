"""Family charts for genealogies and lists of sons (spec 44).

One file per perek, `data/families/<sefer>-<perek>.json`, written by content work
(C-11). The chart is a tree: each person lists their `parents` (a father, or a
wife for a son listed under his mother); the first parent places the person, and
any other parent is drawn as an extra line. The layout is computed here and the
page draws it as SVG, so there is no script. A chart with many people on one
generation is shown as a collapsible outline instead (`MAX_SVG_LEAVES`).
"""

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tssite.library.books import BY_KEY
from tssite.library.schemas import DATA_DIR

log = logging.getLogger(__name__)

DEFAULT_DIR = DATA_DIR / "families"
MAX_SVG_LEAVES = 12
NODE_W, NODE_H, GAP_X, GAP_Y = 104, 50, 14, 38


class Person(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    en: str
    he: str = ""
    parents: list[str] = Field(default_factory=list)
    kind: str = ""  # "wife" is drawn dashed; anything else is a plain box
    note: str = ""


class ChartFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title_en: str
    title_he: str = ""
    verses: str = ""
    people: list[Person]


@dataclass(frozen=True)
class Node:
    id: str
    en: str
    he: str
    kind: str
    note: str
    x: float
    y: float


@dataclass(frozen=True)
class Edge:
    d: str


@dataclass(frozen=True)
class OutlineItem:
    en: str
    he: str
    kind: str
    depth: int
    note: str = ""


@dataclass
class FamilyChart:
    title_en: str
    title_he: str
    verses: str
    width: int = 0
    height: int = 0
    node_w: int = NODE_W
    node_h: int = NODE_H
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    outline: list[OutlineItem] = field(default_factory=list)
    as_outline: bool = False


def _valid(chart: ChartFile) -> str:
    ids = [p.id for p in chart.people]
    if len(set(ids)) != len(ids):
        return "an id appears twice"
    known = set(ids)
    for person in chart.people:
        if any(parent not in known for parent in person.parents):
            return f"{person.id} has a parent that is not in the chart"
    by_id = {p.id: p for p in chart.people}
    for person in chart.people:
        seen: set[str] = set()
        current = person
        while current.parents:
            if current.id in seen:
                return f"{person.id} is its own ancestor"
            seen.add(current.id)
            current = by_id[current.parents[0]]
    return ""


def layout(chart: ChartFile) -> FamilyChart:
    """Place the people: a row per generation, each parent centred over their children."""
    result = FamilyChart(chart.title_en, chart.title_he, chart.verses)
    by_id = {p.id: p for p in chart.people}
    children: dict[str, list[str]] = {p.id: [] for p in chart.people}
    roots: list[str] = []
    for person in chart.people:
        if person.parents:
            children[person.parents[0]].append(person.id)
        else:
            roots.append(person.id)

    depth: dict[str, int] = {}

    def set_depth(pid: str, level: int) -> None:
        depth[pid] = level
        for child in children[pid]:
            set_depth(child, level + 1)

    for root in roots:
        set_depth(root, 0)

    cursor = [0.0]
    xs: dict[str, float] = {}

    def place(pid: str) -> float:
        kids = children[pid]
        if not kids:
            x = cursor[0]
            cursor[0] += NODE_W + GAP_X
        else:
            positions = [place(kid) for kid in kids]
            x = (positions[0] + positions[-1]) / 2
        xs[pid] = x
        return x

    for root in roots:
        place(root)

    leaves = sum(1 for p in chart.people if not children[p.id])
    result.as_outline = leaves > MAX_SVG_LEAVES

    def walk(pid: str, level: int) -> None:
        person = by_id[pid]
        result.outline.append(
            OutlineItem(person.en, person.he, person.kind, level, person.note)
        )
        for kid in children[pid]:
            walk(kid, level + 1)

    for root in roots:
        walk(root, 0)

    levels = max(depth.values(), default=0) + 1
    result.width = int(max(cursor[0] - GAP_X, NODE_W))
    result.height = levels * NODE_H + (levels - 1) * GAP_Y
    for person in chart.people:
        x, y = xs[person.id], depth[person.id] * (NODE_H + GAP_Y)
        result.nodes.append(
            Node(person.id, person.en, person.he, person.kind, person.note, x, y)
        )
        for parent in person.parents:
            px = xs[parent] + NODE_W / 2
            py = depth[parent] * (NODE_H + GAP_Y) + NODE_H
            cx, cy = x + NODE_W / 2, y
            mid = (py + cy) / 2
            result.edges.append(
                Edge(f"M{px:.1f} {py:.1f} V{mid:.1f} H{cx:.1f} V{cy:.1f}")
            )
    return result


@lru_cache(maxsize=32)
def _load(directory: Path, sefer: str, perek: int) -> FamilyChart | None:
    path = directory / f"{sefer}-{perek}.json"
    if sefer not in BY_KEY or not path.is_file():
        return None
    try:
        chart = ChartFile.model_validate(json.loads(path.read_text("utf-8")))
    except (ValidationError, ValueError):
        log.exception("the family chart %s is not valid", path)
        return None
    problem = _valid(chart)
    if problem:
        log.error("the family chart %s is not valid: %s", path, problem)
        return None
    return layout(chart)


def family_chart(
    sefer: str, perek: str, directory: Path = DEFAULT_DIR
) -> FamilyChart | None:
    """The family chart of a perek, or None when there is none (or it is invalid)."""
    if not perek.isdecimal():
        return None
    return _load(directory, sefer, int(perek))


def validate_chart(text: str) -> str:
    """ "" if `text` is a valid chart file, else what is wrong (used by tests and content tools)."""
    try:
        chart = ChartFile.model_validate(json.loads(text))
    except (ValidationError, ValueError) as error:
        return str(error)
    return _valid(chart)
