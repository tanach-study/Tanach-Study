"""OAuth for the connector's personal tools (spec 76), on django-oauth-toolkit.

django-oauth-toolkit (DOT) runs the authorization server: dynamic client
registration (RFC 7591), the consent screen, authorization code + PKCE (S256
only), refresh-token rotation, and the RFC 8414 / RFC 9728 metadata. This module
is the small typed layer over it that the rest of the site uses: who a Bearer
token speaks for and with which scopes, what a learner has connected, and how to
disconnect it. Tokens are stored only as SHA-256 checksums
(COMPLIANT_BCP_RFC9700_TOKEN_STORAGE). Gated by CONNECTOR_OAUTH_ENABLED (D-23).
"""

import datetime
import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from oauth2_provider.models import (
    get_access_token_model,
    get_grant_model,
    get_refresh_token_model,
)

READ_PROGRESS = "read:progress"
WRITE_PROGRESS = "write:progress"
WRITE_REMINDERS = "write:reminders"

# What a client may ask to register (RFC 7591): the authorization-code flow only
REGISTRABLE_GRANTS = frozenset({"authorization_code", "refresh_token"})
REGISTRABLE_RESPONSES = frozenset({"code"})
MAX_REDIRECT_URIS = 5


def oauth_enabled() -> bool:
    return bool(settings.CONNECTOR_ENABLED and settings.CONNECTOR_OAUTH_ENABLED)


@dataclass(frozen=True)
class TokenGrant:
    """A valid access token: the learner it speaks for and what it may do."""

    user: User
    scopes: frozenset[str]
    application_id: int


def checksum(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def grant_for(
    raw_token: str, resource: str, now: datetime.datetime
) -> TokenGrant | None:
    """Who `raw_token` speaks for, if it is a live access token for a learner
    that may be used at `resource` (RFC 8707 audience). None otherwise, including
    the registration tokens DCR hands out (they belong to no learner)."""
    if not raw_token or len(raw_token) > 512:
        return None
    token = (
        get_access_token_model()
        .objects.select_related("user")
        .filter(token_checksum=checksum(raw_token))
        .first()
    )
    if token is None or token.user_id is None or token.application_id is None:
        return None
    expires = token.expires
    if not isinstance(expires, datetime.datetime) or expires <= now:
        return None
    if not token.allows_audience(resource):
        return None
    user = token.user
    if not isinstance(user, User) or not user.is_active:
        return None
    scopes = frozenset(str(token.scope).split()) & frozenset(settings.CONNECTOR_SCOPES)
    return TokenGrant(
        user=user, scopes=scopes, application_id=int(token.application_id)
    )


@dataclass(frozen=True)
class Connection:
    """An app (ChatGPT, Claude…) the learner has connected."""

    application_id: int
    name: str
    scopes: tuple[str, ...]
    connected_at: datetime.datetime
    expires: datetime.datetime | None


def _scopes(scope: str, also: tuple[str, ...] = ()) -> tuple[str, ...]:
    words = {*scope.split(), *also}
    return tuple(s for s in settings.CONNECTOR_SCOPES if s in words)


def connections_for(user: User, now: datetime.datetime) -> list[Connection]:
    """The apps that can still act for this learner, newest first: a live access
    token, or a refresh token that can mint one."""
    found: dict[int, Connection] = {}

    def add(
        app_id: int, name: str, scope: str, created: object, expires: object
    ) -> None:
        assert isinstance(created, datetime.datetime)
        previous = found.get(app_id)
        merged = _scopes(scope, previous.scopes if previous else ())
        if previous is not None and previous.connected_at >= created:
            found[app_id] = Connection(
                app_id, previous.name, merged, previous.connected_at, previous.expires
            )
            return
        found[app_id] = Connection(
            app_id,
            name or "An AI app",
            merged,
            created,
            expires if isinstance(expires, datetime.datetime) else None,
        )

    access = (
        get_access_token_model()
        .objects.filter(user=user, expires__gt=now, application__isnull=False)
        .select_related("application")
    )
    for token in access:
        add(
            int(token.application_id),
            str(token.application.name),
            str(token.scope),
            token.created,
            token.expires,
        )
    refresh = (
        get_refresh_token_model()
        .objects.filter(user=user, revoked__isnull=True, application__isnull=False)
        .select_related("application", "access_token")
    )
    for token in refresh:
        scope = str(token.access_token.scope) if token.access_token is not None else ""
        add(
            int(token.application_id),
            str(token.application.name),
            scope,
            token.created,
            None,
        )
    return sorted(found.values(), key=lambda c: c.connected_at, reverse=True)


def disconnect(user: User, application_id: int) -> int:
    """Revoke every token and pending code this learner gave one app; how many
    were removed. The app must go through consent again to come back."""
    with transaction.atomic():
        grants, _ = (
            get_grant_model()
            .objects.filter(user=user, application_id=application_id)
            .delete()
        )
        refresh, _ = (
            get_refresh_token_model()
            .objects.filter(user=user, application_id=application_id)
            .delete()
        )
        access, _ = (
            get_access_token_model()
            .objects.filter(user=user, application_id=application_id)
            .delete()
        )
    return int(grants) + int(refresh) + int(access)


def _redirect_ok(uri: str) -> bool:
    parts = urlsplit(uri)
    if parts.fragment or not parts.netloc:
        return False
    if parts.scheme == "https":
        return True
    # Loopback http only while developing (the MCP inspector)
    return (
        settings.DEBUG
        and parts.scheme == "http"
        and parts.hostname in {"localhost", "127.0.0.1"}
    )


def registration_problem(metadata: Mapping[str, object]) -> str | None:
    """Why a client registration (RFC 7591) is refused, or None. DOT does the
    full validation; this narrows it to what the connector needs."""
    grants = metadata.get("grant_types", ["authorization_code"])
    if not isinstance(grants, list) or not set(map(str, grants)) <= REGISTRABLE_GRANTS:
        return "only authorization_code (and refresh_token) can be registered"
    responses = metadata.get("response_types", ["code"])
    if (
        not isinstance(responses, list)
        or not set(map(str, responses)) <= REGISTRABLE_RESPONSES
    ):
        return "only the code response type can be registered"
    uris = metadata.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > MAX_REDIRECT_URIS:
        return f"give one to {MAX_REDIRECT_URIS} redirect_uris"
    if not all(isinstance(u, str) and _redirect_ok(u) for u in uris):
        return "redirect_uris must be https"
    name = metadata.get("client_name", "")
    if not isinstance(name, str) or len(name) > 100:
        return "client_name must be a short string"
    return None
