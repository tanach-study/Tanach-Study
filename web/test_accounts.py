from typing import Protocol
from unittest import mock
from urllib.parse import parse_qs, urlparse

from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.views import GoogleOAuth2Adapter
from allauth.socialaccount.providers.oauth2.client import OAuth2Client
from django.contrib.auth import get_user_model
from django.http import HttpRequest
from django.http.response import HttpResponseBase
from django.test import TestCase, override_settings


class _Provider(Protocol):
    def sociallogin_from_response(
        self, request: HttpRequest, response: dict[str, object]
    ) -> object: ...


class _Adapter(Protocol):
    """The part of allauth's Google adapter these tests call (allauth has no types)."""

    def get_provider(self) -> _Provider: ...


GOOGLE_ON = {
    "GOOGLE_LOGIN_ENABLED": True,
    "SOCIALACCOUNT_PROVIDERS": {
        "google": {
            "APPS": [{"client_id": "test-id", "secret": "test-secret"}],
            "SCOPE": ["openid", "profile", "email"],
        }
    },
}
PICTURE = "https://lh3.googleusercontent.com/a/example"


def google_user(**extra: object) -> dict[str, object]:
    return {
        "sub": "1234567890",
        "email": "learner@example.com",
        "email_verified": True,
        "name": "Dina Learner",
        "given_name": "Dina",
        "family_name": "Learner",
        "picture": PICTURE,
        **extra,
    }


@override_settings(**GOOGLE_ON, ACCOUNTS_HOST="")
class AccountsTests(TestCase):
    def sign_in_with_google(self, userinfo: dict[str, object]) -> HttpResponseBase:
        """Run the whole flow with Google's two server-side calls stubbed out."""
        start = self.client.post("/accounts/google/login/")
        self.assertEqual(start.status_code, 302)
        query = parse_qs(urlparse(start["Location"]).query)

        def complete_login(
            adapter: _Adapter,
            request: HttpRequest,
            app: object,
            token: object,
            response: object = None,
            **kwargs: object,
        ) -> object:
            return adapter.get_provider().sociallogin_from_response(request, userinfo)

        with (
            mock.patch.object(
                OAuth2Client, "get_access_token", return_value={"access_token": "t"}
            ),
            mock.patch.object(GoogleOAuth2Adapter, "complete_login", complete_login),
        ):
            return self.client.get(
                "/accounts/google/login/callback/",
                {"code": "abc", "state": query["state"][0]},
            )

    # The login page

    def test_login_page_offers_google_and_nothing_else(self) -> None:
        response = self.client.get("/accounts/login/")
        self.assertContains(response, "Continue with Google")
        self.assertNotContains(response, "password")
        self.assertNotContains(response, "Sign up")

    def test_start_redirects_to_google_with_name_email_and_picture_scopes(self) -> None:
        start = self.client.post("/accounts/google/login/")
        url = urlparse(start["Location"])
        self.assertEqual(url.netloc, "accounts.google.com")
        query = parse_qs(url.query)
        self.assertEqual(query["client_id"], ["test-id"])
        self.assertEqual(set(query["scope"][0].split()), {"openid", "profile", "email"})

    def test_csp_lets_the_google_redirect_through(self) -> None:
        # Chrome checks form-action against the redirect that follows a form post
        response = self.client.get("/accounts/login/")
        self.assertIn(
            "https://accounts.google.com",
            response["Content-Security-Policy"].split("form-action")[1],
        )

    def test_local_signup_and_passwords_do_not_exist(self) -> None:
        for path in (
            "/accounts/signup/",
            "/accounts/password/reset/",
            "/accounts/password/change/",
            "/accounts/email/",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_admin_login_still_uses_a_password(self) -> None:
        response = self.client.get("/admin/login/")
        self.assertContains(response, 'name="password"')

    # Signing in

    def test_first_sign_in_creates_an_account_from_the_google_profile(self) -> None:
        response = self.sign_in_with_google(google_user())
        self.assertRedirects(
            response, "/accounts/today/", fetch_redirect_response=False
        )
        user = get_user_model().objects.get()
        self.assertEqual(user.email, "learner@example.com")
        self.assertEqual(user.get_full_name(), "Dina Learner")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.has_usable_password())
        page = self.client.get("/accounts/profile/")
        self.assertContains(page, "Dina Learner")
        self.assertContains(page, "learner@example.com")
        self.assertContains(page, f'src="{PICTURE}"')
        self.assertContains(page, 'referrerpolicy="no-referrer"')

    def test_signing_in_again_finds_the_same_account_by_google_id(self) -> None:
        self.sign_in_with_google(google_user())
        self.client.post("/accounts/logout/")
        # the email changed at Google; the account is matched by "sub", not email
        self.sign_in_with_google(google_user(email="renamed@example.com"))
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(SocialAccount.objects.count(), 1)

    def test_a_staff_account_with_the_same_email_is_not_merged_or_blocked(self) -> None:
        staff = get_user_model().objects.create_user(
            "staff", email="learner@example.com", password="x", is_staff=True
        )
        self.sign_in_with_google(google_user())
        self.assertEqual(get_user_model().objects.count(), 2)
        social = SocialAccount.objects.get().user
        self.assertNotEqual(social.pk, staff.pk)
        self.assertFalse(social.is_staff)
        self.assertEqual(int(self.client.session["_auth_user_id"]), social.pk)

    def test_a_cancelled_or_failed_sign_in_says_so(self) -> None:
        start = self.client.post("/accounts/google/login/")
        state = parse_qs(urlparse(start["Location"]).query)["state"][0]
        response = self.client.get(
            "/accounts/google/login/callback/",
            {"error": "access_denied", "state": state},
            follow=True,
        )
        self.assertContains(response, "Sign-in cancelled")
        self.assertNotIn("_auth_user_id", self.client.session)

    # The account page and signing out

    def test_account_page_needs_a_sign_in(self) -> None:
        response = self.client.get("/accounts/profile/")
        self.assertRedirects(
            response,
            "/accounts/login/?next=/accounts/profile/",
            fetch_redirect_response=False,
        )

    def test_login_page_sends_a_signed_in_visitor_to_their_account(self) -> None:
        self.sign_in_with_google(google_user())
        response = self.client.get("/accounts/login/")
        self.assertRedirects(
            response, "/accounts/today/", fetch_redirect_response=False
        )

    def test_signing_out_needs_a_post(self) -> None:
        self.sign_in_with_google(google_user())
        self.assertContains(self.client.get("/accounts/logout/"), "Are you sure")
        self.assertIn("_auth_user_id", self.client.session)
        response = self.client.post("/accounts/logout/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    # Caching and hostnames

    def test_account_pages_are_never_cached_or_indexed(self) -> None:
        self.sign_in_with_google(google_user())
        for path in (
            "/accounts/login/",
            "/accounts/profile/",
            "/accounts/today/",
            "/accounts/logout/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                cache_control = response["Cache-Control"]
                self.assertIn("no-store", cache_control)
                self.assertIn("private", cache_control)
                self.assertNotIn("public", cache_control)
                self.assertNotIn("s-maxage", cache_control)
                self.assertEqual(response["X-Robots-Tag"], "noindex")

    def test_redirects_and_errors_are_not_cached_either(self) -> None:
        response = self.client.get("/accounts/profile/")
        self.assertIn("no-store", response["Cache-Control"])
        response = self.client.get("/accounts/signup/")
        self.assertIn("no-store", response["Cache-Control"])

    def test_public_pages_do_not_vary_by_visitor(self) -> None:
        # They are cached and shared; a signed-in visitor must get the same page
        # and no cookie, or one visitor's page could be served to another.
        anonymous = self.client.get("/about/")
        self.sign_in_with_google(google_user())
        for path in ("/", "/about/", "/contact/", "/robots.txt"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("Set-Cookie", response)
                self.assertNotIn("cookie", response.get("Vary", "").lower())
                self.assertIn("s-maxage", response["Cache-Control"])
                self.assertNotIn("private", response["Cache-Control"])
        self.assertEqual(
            self.client.get("/about/").content, anonymous.content, "page changed"
        )

    def test_menu_has_the_same_sign_in_link_for_everyone(self) -> None:
        link = '<a class="top-menu-sign-in" href="/accounts/login/"'
        self.assertContains(self.client.get("/"), link)
        self.sign_in_with_google(google_user())
        self.assertContains(self.client.get("/"), link)

    @override_settings(
        ACCOUNTS_HOST="www.example.com",
        ALLOWED_HOSTS=["www.example.com", "app.example.com"],
    )
    def test_other_hostnames_redirect_to_the_accounts_host(self) -> None:
        response = self.client.get(
            "/accounts/login/?next=/teachers/", HTTP_HOST="app.example.com"
        )
        self.assertRedirects(
            response,
            "http://www.example.com/accounts/login/?next=/teachers/",
            fetch_redirect_response=False,
        )
        self.assertIn("no-store", response["Cache-Control"])
        on_host = self.client.get("/accounts/login/", HTTP_HOST="www.example.com")
        self.assertEqual(on_host.status_code, 200)
        # other pages are left alone
        other = self.client.get("/about/", HTTP_HOST="app.example.com")
        self.assertEqual(other.status_code, 200)


class AccountsOffTests(TestCase):
    """Without Google credentials there is no sign-in at all."""

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_every_accounts_url_is_a_404(self) -> None:
        for path in (
            "/accounts/",
            "/accounts/login/",
            "/accounts/profile/",
            "/accounts/google/login/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertContains(
                    response, "This page doesn't exist", status_code=404
                )

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_the_404_is_never_cached_or_indexed_either(self) -> None:
        response = self.client.get("/accounts/login/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn("public", response["Cache-Control"])
        self.assertEqual(response["X-Robots-Tag"], "noindex")

    @override_settings(GOOGLE_LOGIN_ENABLED=False)
    def test_menu_has_no_sign_in_link(self) -> None:
        self.assertNotContains(self.client.get("/"), "/accounts/login/")
