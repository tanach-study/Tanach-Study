"""The OAuth endpoints for the connector's personal tools (spec 76).

Named in django-oauth-toolkit's "oauth2_provider" namespace, since its views
reverse these names to build the metadata documents. Only the endpoints the
connector needs are mounted (no application-management pages, no device flow,
no OpenID Connect). All are 404s while CONNECTOR_OAUTH_ENABLED is off.
"""

from django.urls import path

from .views import oauth

app_name = "oauth2_provider"

urlpatterns = [
    path(
        ".well-known/oauth-authorization-server",
        oauth.server_metadata,
        name="oauth-server-metadata",
    ),
    path(
        ".well-known/oauth-protected-resource",
        oauth.resource_metadata,
        name="oauth-resource-metadata",
    ),
    path(
        ".well-known/oauth-protected-resource/<path:resource_path>",
        oauth.resource_metadata,
        name="oauth-resource-metadata-path",
    ),
    # The consent screen needs the sign-in session, so it lives under /accounts/
    path("accounts/oauth/authorize/", oauth.authorize, name="authorize"),
    path("o/token/", oauth.token, name="token"),
    path("o/revoke_token/", oauth.revoke_token, name="revoke-token"),
    path("o/register/", oauth.register, name="dcr-register"),
    path(
        "o/register/<str:client_id>/",
        oauth.register_manage,
        name="dcr-register-management",
    ),
]
