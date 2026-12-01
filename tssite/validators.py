import os

from django.core.exceptions import ValidationError
from django.db.models.fields.files import FieldFile


def validate_file_extension(value: FieldFile) -> None:
    ext = os.path.splitext(value.name or "")[1]  # [0] returns path+filename
    valid_extensions = [".mp3", ".m4a", ".wav"]
    if ext.lower() not in valid_extensions:
        raise ValidationError("Unsupported file extension.")
