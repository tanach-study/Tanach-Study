"""The top menu on every public page: Today, Tanach, Parasha, Mishna, Daf and
My Learning, and a Sign in button.

The pages that carry it are cached and shared by CloudFront, so the menu depends
only on the address and the settings, never on who is asking: nothing here reads
`request.user` or a cookie. "My Learning" and "Sign in" are the same links for
everyone: the learner's page behind My Learning (/accounts/today/) sends a
visitor who is not signed in to sign in first, and /accounts/login/ sends one
who is signed in on to their account page. top-menu.js relabels the button
"Account" in the browser when the `ts_signed_in` hint cookie is set.

A section with several programs gets a second row on its pages: the Parasha
pages show Parasha Study, Parasha Plus and This Week under the top row, which
stays the same six words.

The old menu's pages (About, Sign Up, Events, Donate, Contact) and the Library
are in the footer.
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
    MenuLink("Mishna", "/mishna-study/", ("/mishna-study/",)),
    MenuLink("Daf", "/talmud-study/", ("/talmud-study/", "/yerushalmi/")),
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
        items.append(_item(link, path))
    return items


# The second row of a section with several programs, by the top item's label
SUB_LINKS: dict[str, tuple[MenuLink, ...]] = {
    "Parasha": (
        MenuLink("Parasha Study", "/parasha-study/", ("/parasha-study/",)),
        MenuLink("Parasha Plus", "/parasha-plus-study/", ("/parasha-plus-study/",)),
        MenuLink("This Week", "/this-week/", ("/this-week/",)),
    ),
}


def _item(link: MenuLink, path: str) -> MenuItem:
    current = ""
    if path == link.url:
        current = "page"
    elif link.matches(path):
        current = "true"
    return MenuItem(link.label, link.url, current)


def sub_menu(path: str) -> list[MenuItem]:
    """The second row for the page at `path`: the programs of its section, with
    the current one marked, or none outside a section that has one."""
    for link in LINKS:
        subs = SUB_LINKS.get(link.label)
        if subs and link.matches(path):
            return [_item(sub, path) for sub in subs]
    return []


def sign_in_url() -> str:
    """Where the header's Sign in button goes, or "" while Google sign-in is off
    (then /accounts/ is a 404 and the button is left out)."""
    return settings.LOGIN_URL if settings.GOOGLE_LOGIN_ENABLED else ""
