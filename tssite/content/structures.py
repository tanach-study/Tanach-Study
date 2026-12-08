"""Structure overlays (spec 67): check a perek's hand-entered structures and
give the page what it draws. The page shows the plain text; structures.js lays a
structure over it only when the learner switches one on (J26a), and the credit
line shows whenever one is on."""

import string
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError, model_validator

from tssite.content.models import Status, StructureOverlay


class Segment(BaseModel):
    start_verse: int
    end_verse: int
    label: str = ""
    letter: str = ""
    pair_with: int | None = None

    @model_validator(mode="after")
    def _range(self) -> "Segment":
        if self.start_verse < 1 or self.end_verse < self.start_verse:
            message = f"verses {self.start_verse}-{self.end_verse} are not a range"
            raise ValueError(message)
        return self


def parse_units(raw: object) -> list[Segment]:
    """The segments of a structure, checked; raises ValueError with a reason."""
    if not isinstance(raw, list):
        raise ValueError("units must be a list")
    try:
        segments = [Segment.model_validate(item) for item in raw]
    except ValidationError as error:
        raise ValueError(str(error)) from error
    for i, segment in enumerate(segments):
        if segment.pair_with is not None and not 0 <= segment.pair_with < len(segments):
            message = f"unit {i} pairs with {segment.pair_with}, which is not there"
            raise ValueError(message)
    return segments


def letters(segments: Sequence[Segment]) -> list[str]:
    """A letter for each segment: the one entered, or A, B, C... with the mirror
    of a pair getting the prime (A, B, C, B', A')."""
    out = [s.letter for s in segments]
    names = iter(string.ascii_uppercase)
    for i, segment in enumerate(segments):
        if out[i]:
            continue
        partner = segment.pair_with
        if partner is not None and partner < i and out[partner]:
            out[i] = out[partner].rstrip("'") + "'"
        else:
            out[i] = next(names, "?")
    return out


@dataclass(frozen=True)
class OverlayView:
    id: int
    title: str
    source_name: str
    source_url: str
    credit: str
    # [{"start", "end", "label", "letter", "base"}], for the page's script
    segments: tuple[dict[str, object], ...]


def overlays_for(sefer: str, perek: str, corpora: Sequence[str]) -> list[OverlayView]:
    """The perek's published structures. One with bad units is skipped (the admin
    form will not save one, so this only guards old rows)."""
    views: list[OverlayView] = []
    for row in StructureOverlay.objects.filter(
        unit__book__slug=sefer,
        unit__slug=perek,
        unit__book__group__corpus__key__in=list(corpora),
        status=Status.PUBLISHED,
    ):
        try:
            segments = parse_units(row.units)
        except ValueError:
            continue
        names = letters(segments)
        views.append(
            OverlayView(
                id=row.id,
                title=row.title,
                source_name=row.source_name,
                source_url=row.source_url,
                credit=row.credit,
                segments=tuple(
                    {
                        "start": s.start_verse,
                        "end": s.end_verse,
                        "label": s.label,
                        "letter": name,
                        "base": name.rstrip("'"),
                    }
                    for s, name in zip(segments, names, strict=True)
                ),
            )
        )
    return views
