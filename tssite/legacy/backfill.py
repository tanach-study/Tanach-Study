"""Copy the legacy `Class`, `Teamim` and `TalmudStudy` rows into the normalized models.

Used by a migration (with the historical models, so it keeps working however the
models change later) and by `manage.py backfill_library`. It is safe to run any
number of times: it works out what the library should contain from every legacy
row, then creates, updates and deletes to match. Recordings it did not create
(`legacy_key` empty) are never touched.

A node (a book, a unit...) is shared by many legacy rows, which each carried their
own copy of its title, sponsor and sequence. Where the copies disagree, the node
takes the most common value (a tie goes to the first row in the order the pages list
them); every disagreement is returned in `BackfillReport.conflicts`.
"""

from dataclasses import dataclass, field

from django.apps.registry import Apps
from django.db.models import Model

# How the pages order recordings (see tssite.catalog.catalog.RECORD_ORDERING).
LEGACY_ORDERING = (
    "division_sequence",
    "section_sequence",
    "unit_sequence",
    "part_sequence",
    "series_sequence",
    "segment_sequence",
    "-date",
    "id",
)

Row = dict[str, object]
Attrs = dict[str, object]
Key = tuple[str, ...]
NaturalKey = tuple[object, ...]


@dataclass
class Conflict:
    level: str
    key: Key
    kept: Attrs
    other: Attrs

    @property
    def cosmetic(self) -> bool:
        """Only an empty string against a missing value: nothing a reader sees."""
        return all((self.kept[k] or None) == (self.other[k] or None) for k in self.kept)


@dataclass
class BackfillReport:
    created: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    deleted: dict[str, int] = field(default_factory=dict)
    conflicts: list[Conflict] = field(default_factory=list)


def _legacy_key(obj: Model) -> str:
    value = obj.__dict__["legacy_key"]
    if not isinstance(value, str):
        raise TypeError("legacy_key is not set")
    return value


def _legacy_order(legacy_key: str) -> tuple[int, int]:
    """Classes before talmud studies, each by id (as the legacy rows were listed)."""
    kind, _, pk = legacy_key.partition(":")
    return (0 if kind == "class" else 1, int(pk))


def _str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _slug(value: object) -> str:
    """A key part the old data left empty or null: both mean "none" here."""
    return value if isinstance(value, str) else ""


def _blank_none(value: object) -> str | None:
    """Sponsor text: empty means no sponsor."""
    text = _str(value)
    return text if text else None


def _talmud_sponsor_text(lines: tuple[object, object, object]) -> str | None:
    """What `str(TalmudSponsor)` printed: each line behind a space."""
    text = "".join(f" {line}" for line in lines if isinstance(line, str) and line)
    return text or None


@dataclass
class _Nodes:
    """What each level of the tree should hold, keyed by the path to the node.

    Every legacy row votes for the attributes of the nodes above it. A node takes
    the most common vote; a tie goes to the first row in page order.
    """

    level: str
    votes: dict[Key, list[Attrs]] = field(default_factory=dict)

    def want(self, key: Key, attrs: Attrs) -> None:
        self.votes.setdefault(key, []).append(attrs)

    @property
    def wanted(self) -> dict[Key, Attrs]:
        chosen: dict[Key, Attrs] = {}
        for key, votes in self.votes.items():
            counts: dict[str, int] = {}
            for attrs in votes:
                marker = repr(sorted(attrs.items(), key=str))
                counts[marker] = counts.get(marker, 0) + 1
            best = max(counts.values())
            chosen[key] = next(
                attrs
                for attrs in votes
                if counts[repr(sorted(attrs.items(), key=str))] == best
            )
        return chosen

    def conflicts(self) -> list[Conflict]:
        found: list[Conflict] = []
        for key, kept in self.wanted.items():
            seen: set[str] = set()
            for attrs in self.votes[key]:
                marker = repr(sorted(attrs.items(), key=str))
                if attrs != kept and marker not in seen:
                    seen.add(marker)
                    found.append(Conflict(self.level, key, kept, attrs))
        return found


def _sync(
    model: type[Model],
    natural: tuple[str, ...],
    wanted: dict[NaturalKey, Attrs],
    report: BackfillReport,
    label: str,
) -> dict[NaturalKey, int]:
    """Make the table hold exactly `wanted` (natural key -> attributes)."""
    manager = model._default_manager
    existing: dict[NaturalKey, Model] = {}
    for current in manager.all():
        existing[tuple(getattr(current, f) for f in natural)] = current
    to_create: list[Model] = []
    to_update: list[Model] = []
    fields_changed: set[str] = set()
    for natural_key, attrs in wanted.items():
        obj = existing.get(natural_key)
        if obj is None:
            to_create.append(
                model(**dict(zip(natural, natural_key, strict=True)), **attrs)
            )
            continue
        changed = False
        for name, value in attrs.items():
            if getattr(obj, name) != value:
                setattr(obj, name, value)
                fields_changed.add(name)
                changed = True
        if changed:
            to_update.append(obj)
    if to_create:
        manager.bulk_create(to_create)
    if to_update:
        manager.bulk_update(to_update, sorted(fields_changed))
    report.created[label] = len(to_create)
    report.updated[label] = len(to_update)
    ids: dict[NaturalKey, int] = {}
    pk_name = model._meta.pk.name
    for obj in manager.all():
        key = tuple(getattr(obj, f) for f in natural)
        if key in wanted:
            ids[key] = getattr(obj, pk_name)
    return ids


def backfill(apps: Apps) -> BackfillReport:
    report = BackfillReport()
    legacy_class = apps.get_model("tssite", "Class")
    legacy_talmud = apps.get_model("tssite", "TalmudStudy")
    legacy_teamim = apps.get_model("tssite", "Teamim")
    sponsor_model = apps.get_model("tssite", "Sponsor")
    corpus_model = apps.get_model("tssite", "Corpus")
    group_model = apps.get_model("tssite", "BookGroup")
    book_model = apps.get_model("tssite", "Book")
    unit_model = apps.get_model("tssite", "Unit")
    part_model = apps.get_model("tssite", "Part")
    series_model = apps.get_model("tssite", "Series")
    recording_model = apps.get_model("tssite", "Recording")
    reading_model = apps.get_model("tssite", "TeamimReading")

    class_rows: list[Row] = [
        dict(row)
        for row in legacy_class._default_manager.order_by(*LEGACY_ORDERING).values()
    ]
    talmud_rows: list[Row] = [
        dict(row)
        for row in legacy_talmud._default_manager.order_by("id")
        .select_related("seder_sponsor", "masechet_sponsor", "daf_sponsor")
        .values(
            "id",
            "seder",
            "seder_sequence",
            "masechet",
            "masechet_sequence",
            "daf",
            "audio",
            "teacher_id",
            "date",
            "seder_sponsor__line_one",
            "seder_sponsor__line_two",
            "seder_sponsor__line_three",
            "masechet_sponsor__line_one",
            "masechet_sponsor__line_two",
            "masechet_sponsor__line_three",
            "daf_sponsor__line_one",
            "daf_sponsor__line_two",
            "daf_sponsor__line_three",
        )
    ]

    corpora = _Nodes("corpus")
    groups = _Nodes("group")
    books = _Nodes("book")
    units = _Nodes("unit")
    parts = _Nodes("part")
    series = _Nodes("series")
    # Each wanted attribute set holds its sponsor as text until it is resolved.

    @dataclass
    class Placement:
        part: Key
        series: Key

    recording_placements: dict[str, Placement] = {}
    recording_attrs: dict[str, Attrs] = {}

    for row in class_rows:
        division = _slug(row["division"])
        segment = _slug(row["segment"])
        section = _slug(row["section"])
        unit = _slug(row["unit"])
        part = _slug(row["part"])
        series_slug = _slug(row["series"])
        corpus_key = (division,)
        group_key = (division, segment)
        book_key = (division, segment, section)
        unit_key = (division, segment, section, unit)
        part_key = (division, segment, section, unit, part)
        series_key = (division, series_slug)

        def level(prefix: str, row: Row = row) -> Attrs:
            return {
                "name": _str(row[f"{prefix}_name"]),
                "title": _str(row[f"{prefix}_title"]),
                "sequence": _int(row[f"{prefix}_sequence"]),
                "sponsor_text": _blank_none(row[f"{prefix}_sponsor"]),
            }

        corpora.want(corpus_key, level("division"))
        groups.want(group_key, level("segment"))
        books.want(book_key, level("section"))
        units.want(unit_key, level("unit"))
        parts.want(
            part_key,
            {
                **level("part"),
                "start_chapter": _str(row["start_chapter"]),
                "start_verse": _str(row["start_verse"]),
                "end_chapter": _str(row["end_chapter"]),
                "end_verse": _str(row["end_verse"]),
            },
        )
        series.want(series_key, level("series"))

        legacy_key = f"class:{row['id']}"
        recording_placements[legacy_key] = Placement(part_key, series_key)
        recording_attrs[legacy_key] = {
            "teacher_id": _int(row["teacher_id"]),
            "audio": row["audio"] if row["audio"] else None,
            "audio_url": _str(row["audio_url"]),
            "video_url": _str(row["video_url"]),
            "date": row["date"],
        }

    for row in talmud_rows:
        seder = _slug(row["seder"])
        masechet = _slug(row["masechet"])
        daf = str(row["daf"])

        def talmud_sponsor(prefix: str, row: Row = row) -> str | None:
            return _talmud_sponsor_text(
                (
                    row[f"{prefix}__line_one"],
                    row[f"{prefix}__line_two"],
                    row[f"{prefix}__line_three"],
                )
            )

        corpora.want(
            ("talmud",),
            {"name": None, "title": "Talmud", "sequence": 7, "sponsor_text": None},
        )
        groups.want(
            ("talmud", seder),
            {
                "name": "Seder",
                "title": seder.title(),
                "sequence": _int(row["seder_sequence"]) or None,
                "sponsor_text": talmud_sponsor("seder_sponsor"),
            },
        )
        books.want(
            ("talmud", seder, masechet),
            {
                "name": "Masechet",
                "title": masechet.title(),
                "sequence": _int(row["masechet_sequence"]) or None,
                "sponsor_text": talmud_sponsor("masechet_sponsor"),
            },
        )
        units.want(
            ("talmud", seder, masechet, daf),
            {
                "name": "Daf",
                "title": daf,
                "sequence": _int(row["daf"]),
                "sponsor_text": talmud_sponsor("daf_sponsor"),
            },
        )
        part_key = ("talmud", seder, masechet, daf, "")
        parts.want(
            part_key,
            {
                "name": None,
                "title": None,
                "sequence": None,
                "sponsor_text": None,
                "start_chapter": None,
                "start_verse": None,
                "end_chapter": None,
                "end_verse": None,
            },
        )
        series.want(
            ("talmud", ""),
            {"name": None, "title": None, "sequence": None, "sponsor_text": None},
        )
        legacy_key = f"talmud:{row['id']}"
        recording_placements[legacy_key] = Placement(part_key, ("talmud", ""))
        recording_attrs[legacy_key] = {
            "teacher_id": _int(row["teacher_id"]),
            "audio": row["audio"] if row["audio"] else None,
            "audio_url": None,
            "video_url": None,
            "date": row["date"],
        }

    for nodes in (corpora, groups, books, units, parts, series):
        report.conflicts.extend(nodes.conflicts())

    # Sponsors: one row per distinct text.
    texts = {
        attrs["sponsor_text"]
        for nodes in (corpora, groups, books, units, parts, series)
        for attrs in nodes.wanted.values()
        if isinstance(attrs["sponsor_text"], str)
    }
    sponsor_ids = _sync(
        sponsor_model,
        ("text",),
        {(text,): {} for text in sorted(texts)},
        report,
        "sponsor",
    )

    def resolved(attrs: Attrs) -> Attrs:
        out = {k: v for k, v in attrs.items() if k != "sponsor_text"}
        text = attrs["sponsor_text"]
        out["sponsor_id"] = sponsor_ids[(text,)] if isinstance(text, str) else None
        return out

    corpus_ids = _sync(
        corpus_model,
        ("key",),
        {k: resolved(a) for k, a in corpora.wanted.items()},
        report,
        "corpus",
    )

    group_ids = _sync(
        group_model,
        ("corpus_id", "slug"),
        {
            (corpus_ids[key[:1]], key[1]): resolved(attrs)
            for key, attrs in groups.wanted.items()
        },
        report,
        "group",
    )
    # Map the path key of each level to the id of its row.
    group_by_path = {
        key: group_ids[(corpus_ids[key[:1]], key[1])] for key in groups.wanted
    }
    book_ids = _sync(
        book_model,
        ("group_id", "slug"),
        {
            (group_by_path[key[:2]], key[2]): resolved(attrs)
            for key, attrs in books.wanted.items()
        },
        report,
        "book",
    )
    book_by_path = {
        key: book_ids[(group_by_path[key[:2]], key[2])] for key in books.wanted
    }
    unit_ids = _sync(
        unit_model,
        ("book_id", "slug"),
        {
            (book_by_path[key[:3]], key[3]): resolved(attrs)
            for key, attrs in units.wanted.items()
        },
        report,
        "unit",
    )
    unit_by_path = {
        key: unit_ids[(book_by_path[key[:3]], key[3])] for key in units.wanted
    }
    part_ids = _sync(
        part_model,
        ("unit_id", "slug"),
        {
            (unit_by_path[key[:4]], key[4]): resolved(attrs)
            for key, attrs in parts.wanted.items()
        },
        report,
        "part",
    )
    part_by_path = {
        key: part_ids[(unit_by_path[key[:4]], key[4])] for key in parts.wanted
    }
    series_ids = _sync(
        series_model,
        ("corpus_id", "slug"),
        {
            (corpus_ids[(key[0],)], key[1]): resolved(attrs)
            for key, attrs in series.wanted.items()
        },
        report,
        "series",
    )
    series_by_path = {
        key: series_ids[(corpus_ids[(key[0],)], key[1])] for key in series.wanted
    }

    recordings = {
        legacy_key: {
            **attrs,
            "part_id": part_by_path[recording_placements[legacy_key].part],
            "series_id": series_by_path[recording_placements[legacy_key].series],
        }
        # New recordings are numbered in the legacy ids' order, so a query that
        # leaves ties to the database lists them as the legacy table did.
        for legacy_key, attrs in sorted(
            recording_attrs.items(), key=lambda item: _legacy_order(item[0])
        )
    }
    recording_ids = _sync_by_legacy_key(
        recording_model, recordings, report, "recording"
    )

    readings: dict[str, Attrs] = {}
    for teamim in legacy_teamim._default_manager.order_by("id").values(
        "id", "reader_id", "audio", "post_id"
    ):
        recording_id = recording_ids.get(f"class:{teamim['post_id']}")
        if recording_id is None:
            continue
        readings[f"teamim:{teamim['id']}"] = {
            "recording_id": recording_id,
            "reader_id": _int(teamim["reader_id"]),
            "audio": teamim["audio"] if teamim["audio"] else None,
        }
    _sync_by_legacy_key(reading_model, readings, report, "teamim reading")
    return report


def _sync_by_legacy_key(
    model: type[Model],
    wanted: dict[str, Attrs],
    report: BackfillReport,
    label: str,
) -> dict[str, int]:
    """Like `_sync`, for rows keyed by `legacy_key`, deleting copies whose source is gone."""
    manager = model._default_manager
    existing = {
        _legacy_key(obj): obj for obj in manager.filter(legacy_key__isnull=False)
    }
    to_create: list[Model] = []
    to_update: list[Model] = []
    fields_changed: set[str] = set()
    for legacy_key, attrs in wanted.items():
        obj = existing.get(legacy_key)
        if obj is None:
            to_create.append(model(legacy_key=legacy_key, **attrs))
            continue
        changed = False
        for name, value in attrs.items():
            current = getattr(obj, name)
            if name == "audio":
                current = current.name or None
            if current != value:
                setattr(obj, name, value)
                fields_changed.add(name)
                changed = True
        if changed:
            to_update.append(obj)
    stale = [obj.pk for key, obj in existing.items() if key not in wanted]
    if to_create:
        manager.bulk_create(to_create)
    if to_update:
        manager.bulk_update(to_update, sorted(fields_changed))
    if stale:
        manager.filter(pk__in=stale).delete()
    report.created[label] = len(to_create)
    report.updated[label] = len(to_update)
    report.deleted[label] = len(stale)
    return {
        _legacy_key(obj): obj.pk for obj in manager.filter(legacy_key__isnull=False)
    }


__all__ = ["BackfillReport", "Conflict", "backfill"]
