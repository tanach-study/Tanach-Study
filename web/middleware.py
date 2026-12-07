from collections.abc import Callable

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils import translation
from django.utils.cache import add_never_cache_headers
from django.views.defaults import page_not_found

from tssite.progress.api import interface_language


class ContentSecurityPolicyMiddleware:
    """Send the Content-Security-Policy headers on HTML responses.

    settings.CONTENT_SECURITY_POLICY is enforced; the stricter
    settings.CONTENT_SECURITY_POLICY_REPORT_ONLY only shows violations in the
    browser console, so it can be tried out before it is enforced.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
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

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        try:
            host = request.get_host().split(":")[0].lower()
        except DisallowedHost:
            return response
        if host in settings.NOINDEX_HOSTS:
            response["X-Robots-Tag"] = "noindex"
        return response


class AccountsMiddleware:
    """Keep /accounts/ (sign-in and the account page) private to one hostname.

    - Off (404) until Google sign-in is configured (settings.GOOGLE_LOGIN_ENABLED).
    - On any hostname but settings.ACCOUNTS_HOST, redirect to that host: it is
      the one redirect URI Google knows, and session cookies stay on it.
    - Never cached (by CloudFront or a browser) and never indexed: these
      responses are different for every visitor.
    """

    PREFIX = "/accounts/"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not request.path.startswith(self.PREFIX):
            return self.get_response(request)
        host = settings.ACCOUNTS_HOST
        if not settings.GOOGLE_LOGIN_ENABLED:
            # Render the 404 here: an exception raised from a middleware becomes
            # a response only after it has left this one, without our headers.
            response: HttpResponse = page_not_found(
                request, Http404("Sign-in is not configured")
            )
        elif host and request.get_host().split(":")[0].lower() != host:
            response = HttpResponseRedirect(
                f"{request.scheme}://{host}{request.get_full_path()}"
            )
        else:
            response = self.get_response(request)
            self._set_signed_in_hint(request, response)
        add_never_cache_headers(response)
        response["X-Robots-Tag"] = "noindex"
        return response

    @staticmethod
    def _set_signed_in_hint(request: HttpRequest, response: HttpResponse) -> None:
        """Keep a script-readable "someone is signed in" cookie in step.

        The session cookie is HttpOnly, so the public pages' scripts cannot tell
        whether to ask /accounts/ for anything personal. This cookie (no secret
        in it, set only on /accounts/ responses, never on a cached page) lets
        them skip the request for the visitors who are not signed in.
        """
        user = getattr(request, "user", None)
        name = settings.SIGNED_IN_HINT_COOKIE
        signed_in = user is not None and user.is_authenticated
        if signed_in and request.COOKIES.get(name) != "1":
            response.set_cookie(
                name,
                "1",
                max_age=settings.SESSION_COOKIE_AGE,
                secure=settings.SESSION_COOKIE_SECURE,
                httponly=False,
                samesite="Lax",
            )
        elif not signed_in and name in request.COOKIES:
            response.delete_cookie(name, samesite="Lax")


HEBREW_PREFIX = "/he/"


class UrlLanguageMiddleware:
    """The interface language of a public page comes from the URL and nothing else.

    /he/... is the Hebrew interface and every other path is English. It is not
    read from a cookie or Accept-Language (Django's LocaleMiddleware does both,
    and adds `Vary`), because CloudFront keeps one copy of each page for every
    visitor. With settings.HEBREW_INTERFACE_ENABLED off (D-32) nothing is ever
    activated in Hebrew, so /he/ does not match a route and is a 404.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        hebrew = settings.HEBREW_INTERFACE_ENABLED and (
            request.path_info.startswith(HEBREW_PREFIX)
            or request.path_info == HEBREW_PREFIX.rstrip("/")
        )
        language = "he" if hebrew else "en"
        translation.activate(language)
        try:
            response = self.get_response(request)
            response.headers.setdefault(
                "Content-Language", translation.get_language() or language
            )
        finally:
            translation.deactivate()
        return response


class AccountLanguageMiddleware:
    """A learner's own pages (/accounts/) use the language they chose in their
    settings (LearnerSettings.ui_language), not a prefix: they are never cached,
    so reading who is signed in is fine here."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if (
            settings.HEBREW_INTERFACE_ENABLED
            and request.path_info.startswith(AccountsMiddleware.PREFIX)
            and user is not None
            and user.is_authenticated
        ):
            language = interface_language(user)
            translation.activate(language)
        return self.get_response(request)
