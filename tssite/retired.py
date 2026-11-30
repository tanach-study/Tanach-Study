"""Names the old migrations still import.

Migrations record a field's `upload_to` function by its dotted path, so the
functions the removed `Class`, `Teamim` and `TalmudStudy` models used must stay
importable (from `tssite.models`) for the migration history to load. Nothing calls
them: recordings are stored by `tssite.media.models`.
"""


def _retired(instance: object, filename: str) -> str:
    raise RuntimeError("the legacy models were removed; use tssite.media.models")


def get_class_audio_location(instance: object, filename: str) -> str:
    return _retired(instance, filename)


def get_teamim_audio_location(instance: object, filename: str) -> str:
    return _retired(instance, filename)


def get_talmud_audio_location(instance: object, filename: str) -> str:
    return _retired(instance, filename)
