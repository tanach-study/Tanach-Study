"""How a learner likes the text of a perek (spec 34): the keys of
`LearnerSettings.text_prefs`, checked when they are read, so a bad value saved
by an old or hostile client falls back to the default instead of reaching a page."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

Size = Literal["s", "m", "l", "xl"]
Layout = Literal["side", "stacked", "hebrew", "english", "linear"]
View = Literal["verse", "perek"]


class TextPrefs(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    teamim: bool = False
    nikud: bool = True
    size: Size = "m"
    layout: Layout = "hebrew"
    high_contrast: bool = False
    # Spec 36: section breaks made visible, and the whole perek as one block
    sections: bool = False
    view: View = "verse"
    # Spec 39: tap a Hebrew word for its meaning
    words: bool = False


class PostedTextPrefs(TextPrefs):
    """What a client may save: every value exactly the right type, no extra keys
    (reading is lenient so old data never breaks a page; saving is not)."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def read_prefs(raw: object) -> TextPrefs:
    """The preferences in `raw` (whatever the column holds); the defaults for
    anything missing or invalid."""
    if not isinstance(raw, dict):
        return TextPrefs()
    try:
        return TextPrefs.model_validate(raw)
    except ValidationError:
        # keep the keys that are fine, drop the ones that are not
        good: dict[str, object] = {}
        for key, value in raw.items():
            try:
                TextPrefs.model_validate({key: value})
            except ValidationError:
                continue
            good[str(key)] = value
        return TextPrefs.model_validate(good)
