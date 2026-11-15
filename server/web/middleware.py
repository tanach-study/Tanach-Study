from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponseRedirect
from django.utils.cache import patch_cache_control


def _request_host(request):
    try:
        return request.get_host().split(":")[0].lower()
    except DisallowedHost:
        return None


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
        if _request_host(request) in settings.NOINDEX_HOSTS:
            response["X-Robots-Tag"] = "noindex"
        return response


class RootRedirectMiddleware:
    """Send "/" on certain hostnames to another site.

    The old Gatsby site at app.tanachstudy.com redirected its home page to the
    main website; settings.ROOT_REDIRECT_HOSTS and ROOT_REDIRECT_URL keep that.
    Other hostnames still get the normal "/" page.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.path == "/"
            and _request_host(request) in settings.ROOT_REDIRECT_HOSTS
        ):
            return HttpResponseRedirect(settings.ROOT_REDIRECT_URL)
        return self.get_response(request)


class PageCacheMiddleware:
    """Let a CDN cache the public pages for a while.

    Only successful GET and HEAD responses of the views in web.views are
    marked cacheable, and only when the view hasn't set its own Cache-Control
    and isn't setting a cookie. The admin, the feeds and the API are never
    touched. Pages built only from JSON files (STATIC_VIEWS) are cached for
    STATIC_PAGE_CACHE_SECONDS, the rest, which read the database, for
    PAGE_CACHE_SECONDS. s-maxage is for the CDN; browsers only keep a page for
    BROWSER_CACHE_SECONDS.
    """

    STATIC_VIEWS = {"mishna_parts", "talmud_parts", "yerushalmi", "manifest"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        match = getattr(request, "resolver_match", None)
        if (
            match is None
            or request.method not in ("GET", "HEAD")
            or response.status_code != 200
            or response.has_header("Cache-Control")
            or response.cookies
            or not match.func.__module__.startswith("web.views")
        ):
            return response
        if match.func.__name__ in self.STATIC_VIEWS:
            seconds = settings.STATIC_PAGE_CACHE_SECONDS
        else:
            seconds = settings.PAGE_CACHE_SECONDS
        if seconds > 0:
            patch_cache_control(
                response,
                public=True,
                max_age=settings.BROWSER_CACHE_SECONDS,
                s_maxage=seconds,
            )
        return response
