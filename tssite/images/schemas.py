"""The shape of a pilot file (`see-it-shoftim.json`) that `import_see_it` reads."""

from pydantic import BaseModel, ConfigDict, Field


class RavFlag(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    note: str = ""


class ImageRecord(BaseModel):
    """One picture. The JSON's review fields are read but never trusted: an
    imported picture always starts as pending."""

    model_config = ConfigDict(extra="ignore")

    id: str
    cdn_key: str
    file: str
    width: int = 0
    height: int = 0
    thumb_file: str = ""
    thumb_cdn_key: str = ""
    thumb_width: int = 0
    thumb_height: int = 0
    title_en: str = ""
    title_he: str = ""
    description: str = ""
    author: str = ""
    licence: str
    licence_name: str = ""
    licence_url: str = ""
    source_name: str = ""
    source_url: str = ""
    file_url: str = ""
    attribution: str = ""
    kind: str = "photo"
    sensitive: bool = False
    rav_flag: RavFlag | None = None
    rights_note: str = ""
    crop_note: str = ""
    cropped_from_stereograph: bool = False


class UseRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    image: str
    book: str
    chapter: int
    verse_start: int
    verse_end: int
    word: str = ""
    caption_en: str = ""
    caption_he: str = ""
    why: str = ""
    sort: int = 0


class PilotFile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    images: list[ImageRecord] = Field(default_factory=list)
    uses: list[UseRecord] = Field(default_factory=list)
