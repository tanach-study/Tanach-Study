"""The brand (brand guide v1.0, docs/design/): what templates and the manifest share.

The colours and font families live as CSS custom properties in
web/static/web/css/brand.css; this module holds what HTML and the manifest need
outside CSS (the theme colour, the font stylesheet, the logos and the icons).
web/test_brand.py checks that the colours here match the stylesheet's.

The logo and icon files are the brand's logo package, unchanged, on the CDN under
BRAND_DIR (never in the repository or the image). A new version of the package
goes in a new directory, so the CDN never serves an old file under a new name.
"""

from dataclasses import dataclass

from django.conf import settings

# The browser's theme colour (pages' <meta name="theme-color"> and the manifest):
# Tanach teal, --ts-teal in brand.css.
THEME_COLOR = "#00748d"
# The splash background the manifest asks for: cream, the page background
# (--ts-cream).
MANIFEST_BACKGROUND = "#f6efe0"

# The one stylesheet that loads the brand's web fonts, for every page. Manrope is
# for big numbers; the wordmark is always the outlined logo file, never type.
FONTS_URL = (
    "https://fonts.googleapis.com/css2"
    "?family=Source+Sans+3:ital,wght@0,400;0,600;1,400"
    "&family=Poppins:wght@600"
    "&family=Manrope:wght@700"
    "&family=Heebo:wght@600"
    "&family=Frank+Ruhl+Libre:wght@400;700"
    "&display=swap"
)

BRAND_DIR = "assets/brand/v1"


def cdn_url(path: str) -> str:
    """The absolute URL of a file in the brand's directory on the CDN."""
    return f"{settings.CDN_BASE_URL}/{BRAND_DIR}/{path}"


@dataclass(frozen=True)
class Logo:
    """One logo file, with the text that stands for it and its size in the file.

    The size goes on the <img> so the page keeps its place while the file loads;
    CSS sets the size it is shown at.
    """

    path: str
    alt: str
    width: int
    height: int

    @property
    def url(self) -> str:
        return cdn_url(self.path)


# The site header: horizontal, without the Hebrew line (the guide's web header).
HEADER_LOGO = Logo(
    "svg/tanach-study_horizontal-nohebrew_color-on-light.svg", "Tanach Study", 952, 212
)
# The footer, on the dark ground: horizontal with Hebrew, the "on dark" file.
FOOTER_LOGO = Logo(
    "svg/tanach-study_horizontal-hebrew_color-on-dark.svg",
    "Tanach Study תנ״ך",
    952,
    212,
)
# The primary logo (horizontal with Hebrew), where there is room.
PRIMARY_LOGO = Logo(
    "svg/tanach-study_horizontal-hebrew_color-on-light.svg",
    "Tanach Study תנ״ך",
    952,
    212,
)


@dataclass(frozen=True)
class Tagline:
    """The site-wide tagline: English first, the Hebrew beside it.

    The Hebrew is drawn in Hebrew script (lang="he", dir="rtl"), with its gershayim
    (״) exactly as written.
    """

    english: str
    hebrew: str


TAGLINE = Tagline("Word by word. Pasuk by pasuk.", "מאל״ף ועד תי״ו")


@dataclass(frozen=True)
class Icon:
    """One favicon or app icon in the brand's directory on the CDN."""

    path: str
    sizes: str
    type: str
    # "any" or "maskable", for the manifest.
    purpose: str = "any"

    @property
    def url(self) -> str:
        return cdn_url(self.path)


# The tab icons: the .ico (16, 32 and 48 px) for every browser, then the SVG,
# which browsers that support it prefer.
FAVICONS: tuple[Icon, ...] = (
    Icon("favicons/favicon.ico", "16x16 32x32 48x48", "image/x-icon"),
    Icon("favicons/favicon.svg", "any", "image/svg+xml"),
)
# The home-screen icon iOS uses (180 px).
APPLE_TOUCH_ICON = Icon("favicons/apple-touch-icon.png", "180x180", "image/png")
# The manifest's icons (installed web app, Android home screen).
MANIFEST_ICONS: tuple[Icon, ...] = (
    Icon("favicons/android-chrome-192x192.png", "192x192", "image/png"),
    Icon("favicons/android-chrome-512x512.png", "512x512", "image/png"),
    Icon("favicons/maskable-icon-192x192.png", "192x192", "image/png", "maskable"),
    Icon("favicons/maskable-icon-512x512.png", "512x512", "image/png", "maskable"),
)


def context() -> dict[str, object]:
    """What the brand partials (web/partials/brand_head.html, logo.html,
    tagline.html) need.

    Templates read it as `brand`, from the site_chrome context processor.
    """
    return {
        "theme_color": THEME_COLOR,
        "fonts_url": FONTS_URL,
        "favicons": FAVICONS,
        "apple_touch_icon": APPLE_TOUCH_ICON,
        "header_logo": HEADER_LOGO,
        "footer_logo": FOOTER_LOGO,
        "primary_logo": PRIMARY_LOGO,
        "tagline": TAGLINE,
    }
