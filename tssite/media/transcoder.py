"""Elastic Transcoder: the admin asks it to re-encode every uploaded recording."""

import os
from typing import Protocol

import boto3
from django.conf import settings
from django.db.models.fields.files import FieldFile


class TranscoderClient(Protocol):
    """The one Elastic Transcoder call the admin makes (boto3 ships no types)."""

    def create_job(
        self,
        *,
        PipelineId: str,
        Input: dict[str, str],
        Output: dict[str, str],
    ) -> object: ...


client: TranscoderClient | None
# Only initialize boto3 client if not in CI environment
if not os.getenv("CI"):
    client = boto3.client(
        "elastictranscoder",
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_REGION,
    )
else:
    client = None


def create_transcoder_job(audio_field: FieldFile) -> None:
    if client is None:
        raise Exception("client not initialized")
    pipeline_id = settings.AWS_TRANSCODER_PIPELINE_ID
    preset_id = settings.AWS_TRANSCODER_PRESET_ID
    if pipeline_id is None or preset_id is None:
        raise Exception("the Elastic Transcoder pipeline and preset are not set")

    s3_key = str(audio_field)

    client.create_job(
        PipelineId=pipeline_id,
        Input={
            "Key": s3_key,
        },
        Output={
            "Key": s3_key,
            "PresetId": preset_id,
        },
    )
    print("created transcoder job")
