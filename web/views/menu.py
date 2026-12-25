"""The top menu on every public page: Today, Tanach, Parasha, Library, My Learning.

The pages that carry it are cached and shared by CloudFront, so the menu depends
only on the address and the settings, never on who is asking: nothing here reads
`request.user` or a cookie. "My Learning" is the same link for everyone; the
learner's page behind it (/accounts/today/) sends a visitor who is not signed in
to sign in first, and comes back afterwards.

The old menu's pages (About, Sign Up, Events, Donate, Contact, Sign In) are in
the footer.
"""

from dataclasses import dataclass

from django.conf import settings

MY_LEARNING_URL = "/accounts/today/"


@dataclass(frozen=True)
class MenuLink:
    label: str
    url: str
    # The address prefixes that make this item the current one ("/" matches only
    # the home page itself)
    sections: tuple[str, ...]
    # Shown only while Google sign-in is on: /accounts/ is a 404 until then
    needs_sign_in: bool = False

    def matches(self, path: str) -> bool:
        return any(
            path == section if section == "/" else path.startswith(section)
            for section in self.sections
        )


LINKS: tuple[MenuLink, ...] = (
    # The home page leads with today's learning; the schedules say what is
    # learned on which day
    MenuLink("Today", "/", ("/", "/schedules/", "/schedule/")),
    MenuLink(
        "Tanach",
        "/tanach-study/",
        (
            "/tanach-study/",
            "/sefer-study/",
            "/sefer-study-torah/",
            "/sefer-study-navi/",
            "/sefer-study-ketubim/",
            "/tehillim-study/",
        ),
    ),
    MenuLink(
        "Parasha",
        "/parasha-study/",
        ("/parasha-study/", "/parasha-plus-study/", "/this-week/"),
    ),
    # Every recording, and the programs and teachers the menu does not name
    MenuLink(
        "Library",
        "/library/",
        (
            "/library/",
            "/teachers/",
            "/mishna-study/",
            "/talmud-study/",
            "/yerushalmi/",
            "/emunah-study/",
        ),
    ),
    MenuLink("My Learning", MY_LEARNING_URL, ("/accounts/",), needs_sign_in=True),
)


@dataclass(frozen=True)
class MenuItem:
    label: str
    url: str
    # "page" when the item is this page, "true" when the page is in its section,
    # "" otherwise: the value of aria-current
    current: str


def top_menu(path: str) -> list[MenuItem]:
    """The menu's items for the page at `path`, with the current one marked."""
    items: list[MenuItem] = []
    for link in LINKS:
        if link.needs_sign_in and not settings.GOOGLE_LOGIN_ENABLED:
            continue
        current = ""
        if path == link.url:
            current = "page"
        elif link.matches(path):
            current = "true"
        items.append(MenuItem(link.label, link.url, current))
    return items
