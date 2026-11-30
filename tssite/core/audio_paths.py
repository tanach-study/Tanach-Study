"""Where an uploaded recording is stored, from where it sits in the library.

The paths are the ones the original `Class`, `Teamim` and `TalmudStudy` models
chose, kept exactly: the files already uploaded live at them, and the admin
uses the same names for new uploads. `division` is the corpus key; `segment`,
`section`, `unit`, `part` and `series` are the slugs of the group, book, unit,
part and series.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AudioKey:
    division: str
    segment: str | None
    section: str
    section_title: str | None
    unit: str
    part: str | None
    series: str | None
    teacher_string: str


_NACH_BASES = {
    "neviim_rishonim": "archives/Neviim Rishonim",
    "neviim_aharonim": "archives/Neviim Aharonim",
    "tere_assar": "archives/Tere Asar",
}


def _nach_file(key: AudioKey) -> str:
    if key.part is not None and key.part != "":
        return f"{key.section}-{key.unit}{key.part}"
    return f"{key.section}-{key.unit}"


def class_audio_path(key: AudioKey) -> str:
    if key.division == "torah":
        return f"archives/Torah/{key.section_title}/{key.unit}-{key.part}.mp3"
    if key.division in _NACH_BASES:
        base = _NACH_BASES[key.division]
        return f"{base}/{key.section.title()}/{_nach_file(key)}.mp3"
    if key.division == "ketuvim":
        return f"archives/Ketuvim/{key.section_title}/{_nach_file(key)}.mp3"
    if key.division == "parasha":
        common = (
            f"archives/parasha/{key.segment}/{key.segment}-{key.section}-{key.unit}"
        )
        if key.series is not None and key.series != "first":
            return f"{common}-{key.series}-{key.teacher_string}.mp3"
        return f"{common}-{key.teacher_string}.mp3"
    if key.division == "mishna":
        file = f"{key.segment}-{key.section}-{key.unit}-{key.part}-{key.teacher_string}"
        return f"archives/mishna/{key.segment}/{key.section}/{file}.mp3"
    raise ValueError(f"division is invalid: {key.division}")


def teamim_audio_path(key: AudioKey, reader_string: str) -> str:
    """The key is the recording the reading goes with (its teacher, not the reader)."""
    if key.division == "torah":
        return (
            f"archives/Torah/{key.section_title}/recordings/"
            f"{reader_string}-{key.unit}-{key.part}-teamim.mp3"
        )
    if key.division in _NACH_BASES:
        base = _NACH_BASES[key.division]
        return (
            f"{base}/{key.section.title()}/recordings/"
            f"{reader_string}-{_nach_file(key)}-teamim.mp3"
        )
    if key.division == "ketuvim":
        return (
            f"archives/Ketuvim/{key.section_title}/recordings/"
            f"{reader_string}-{_nach_file(key)}-teamim.mp3"
        )
    if key.division == "parasha":
        return (
            f"archives/parasha/{key.segment}/recordings/"
            f"{reader_string}-{key.segment}-{key.section}-{key.unit}-teamim.mp3"
        )
    if key.division == "mishna":
        # TODO(joey): remove teacher_string, add reader_string
        file = f"{key.segment}-{key.section}-{key.unit}-{key.part}-{key.teacher_string}"
        return (
            f"archives/mishna/{key.segment}/{key.section}/recordings/{file}-teamim.mp3"
        )
    raise ValueError(f"division is invalid: {key.division}")


def talmud_audio_path(seder: str, masechet: str, daf: int, teacher_string: str) -> str:
    file = f"{seder}-{masechet}-{daf}-{teacher_string}"
    return f"archives/talmud/{seder}/{masechet}/{file}.mp3"
