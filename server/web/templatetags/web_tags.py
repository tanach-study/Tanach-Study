from django import template
from django.conf import settings

register = template.Library()


@register.filter
def cdn_url(value):
    """Turn a stored file path into a full URL on the CDN.

    Uploaded files are stored as paths like "/archives/Torah/...mp3". Absolute
    URLs (which a storage backend with a custom domain would return) are left
    as they are.
    """
    if not value:
        return ""
    value = str(value)
    if value.startswith(("http://", "https://")):
        return value
    return f"{settings.CDN_BASE_URL}/{value.lstrip('/')}"
