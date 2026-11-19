from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponsePermanentRedirect


class NoIndexMiddleware:
    """Ask search engines not to index responses served on certain hostnames.

    The hosts come from settings.NOINDEX_HOSTS. This is keyed on the hostname
    (not applied globally) so the same deployment can serve a hostname that
    must stay indexable.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            host = request.get_host().split(":")[0].lower()
        except DisallowedHost:
            return response
        if host in settings.NOINDEX_HOSTS:
            response["X-Robots-Tag"] = "noindex"
        return response


class CanonicalHostMiddleware:
    """Send visitors on the hostnames in CANONICAL_REDIRECT_HOSTS to CANONICAL_HOST.

    The path and query string are kept. Nothing happens while either setting is
    empty, so this can ship before the canonical hostname goes live.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.CANONICAL_HOST and settings.CANONICAL_REDIRECT_HOSTS:
            try:
                host = request.get_host().split(":")[0].lower()
            except DisallowedHost:
                host = ""
            if host in settings.CANONICAL_REDIRECT_HOSTS:
                return HttpResponsePermanentRedirect(
                    f"https://{settings.CANONICAL_HOST}{request.get_full_path()}"
                )
        return self.get_response(request)
