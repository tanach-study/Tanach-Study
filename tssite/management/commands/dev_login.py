"""Sign in as a test learner in development, without Google.

Prints a session cookie for a (new or existing) user with no password, so a
browser or Playwright can open the learner's pages for screenshots:

    CI=true SECRET_KEY=dev DEBUG=1 uv run python manage.py dev_login dina
    # -> sessionid=<key>   (set it on localhost, then open /accounts/...)

It refuses to run unless DEBUG is on, and never for a staff account. This is
the development stand-in for "Sign in with Google"; it is not a URL, so there is
nothing to switch off in production.
"""

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.core.management.base import BaseCommand, CommandError, CommandParser


class Command(BaseCommand):
    help = "Print a session cookie for a test learner (DEBUG only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("username", nargs="?", default="dina")
        parser.add_argument("--first-name", default="")

    def handle(self, *args: object, **options: object) -> None:
        if not settings.DEBUG:
            raise CommandError("Only for development: set DEBUG=1.")
        username = str(options["username"])
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "first_name": str(options["first_name"]) or username.title(),
                "email": f"{username}@example.com",
            },
        )
        if created:
            user.set_unusable_password()
            user.save()
        if user.is_staff or user.is_superuser:
            raise CommandError("Not for staff accounts.")
        session = SessionStore()
        session[SESSION_KEY] = str(user.pk)
        session[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
        session[HASH_SESSION_KEY] = user.get_session_auth_hash()
        session.create()
        self.stdout.write(f"{settings.SESSION_COOKIE_NAME}={session.session_key}")
