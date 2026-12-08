"""{% transcript_attr recording_id %}: ` data-transcript` on a player whose
recording has a published transcript (spec 48), so transcript.js gives it a
Transcript button. Nothing (and no query) while TRANSCRIPT_PLAYER_ENABLED is off."""

from django import template
from django.conf import settings
from django.utils.safestring import SafeString, mark_safe

from tssite.transcripts.api import has_published_transcript

register = template.Library()


@register.simple_tag
def transcript_attr(recording_id: int | None) -> SafeString:
    if not settings.TRANSCRIPT_PLAYER_ENABLED or not recording_id:
        return mark_safe("")
    if not has_published_transcript(int(recording_id)):
        return mark_safe("")
    return mark_safe(" data-transcript")
