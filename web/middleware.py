from django.conf import settings
from django.core.exceptions import DisallowedHost


class ContentSecurityPolicyMiddleware:
    """Send the Content-Security-Policy headers on HTML responses.

    settings.CONTENT_SECURITY_POLICY is enforced; the stricter
    settings.CONTENT_SECURITY_POLICY_REPORT_ONLY only shows violations in the
    browser console, so it can be tried out before it is enforced.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.get("Content-Type", "").startswith("text/html"):
            response.headers.setdefault(
                "Content-Security-Policy", settings.CONTENT_SECURITY_POLICY
            )
            response.headers.setdefault(
                "Content-Security-Policy-Report-Only",
                settings.CONTENT_SECURITY_POLICY_REPORT_ONLY,
            )
        return response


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
