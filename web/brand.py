"""The brand (brand guide v1.0, docs/design/): what templates and the manifest share.

The colours and font families live as CSS custom properties in
web/static/web/css/brand.css; this module holds what HTML and the manifest need
outside CSS (the theme colour, the font stylesheet, the logo and the favicons).
web/test_brand.py checks that the colours here match the stylesheet's.

New images go on the CDN under assets/, never in the repository or the image.
The app icons still in web/static/web/icons/ are served from there until the
brand's icon set is on the CDN.
"""

from dataclasses import dataclass

from django.conf import settings
from django.templatetags.static import static

# The browser's theme colour (pages' <meta name="theme-color"> and the manifest):
# Tanach teal, --ts-teal in brand.css.
THEME_COLOR = "#00748d"
# The splash background the manifest asks for: cream, the page background
# (--ts-cream).
MANIFEST_BACKGROUND = "#f6efe0"

# The one stylesheet that loads the brand's web fonts, for every page.
FONTS_URL = (
    "https://fonts.googleapis.com/css2"
    "?family=Source+Sans+3:ital,wght@0,400;0,600;1,400"
    "&family=Poppins:wght@600"
    "&family=Manrope:wght@700"
    "&family=Heebo:wght@600"
    "&family=Frank+Ruhl+Libre:wght@400;700"
    "&display=swap"
)

# The header logo, a path on the CDN.
LOGO = "assets/marketing/ee718a68-Tanach-Study-Logo-CLEAN.png"
LOGO_ALT = "Tanach Study"


@dataclass(frozen=True)
class Icon:
    """One favicon or app icon.

    path is on the CDN, or a static file when it starts with "web/".
    """

    path: str
    sizes: str
    type: str
    # "any" or "maskable", for the manifest.
    purpose: str = "any"

    @property
    def url(self) -> str:
        return static(self.path) if self.path.startswith("web/") else cdn_url(self.path)


# The tab icons, most preferred last (browsers take the last one they support).
FAVICONS: tuple[Icon, ...] = (
    Icon("assets/marketing/f2c1c93c-favicon.ico", "48x48", "image/x-icon"),
    Icon("web/icons/favicon-32x32.png", "32x32", "image/png"),
)
# The home-screen icon iOS uses.
APPLE_TOUCH_ICON = Icon("web/icons/icon-192x192.png", "192x192", "image/png")
# The manifest's icons (installed web app, Android home screen).
MANIFEST_ICONS: tuple[Icon, ...] = tuple(
    Icon(f"web/icons/icon-{size}x{size}.png", f"{size}x{size}", "image/png")
    for size in (48, 72, 96, 144, 192, 256, 384, 512)
)


def cdn_url(path: str) -> str:
    """The absolute URL of a brand file on the CDN."""
    return f"{settings.CDN_BASE_URL}/{path}"


def context() -> dict[str, object]:
    """What the brand partials (web/partials/brand_head.html, logo.html) need.

    Templates read it as `brand`, from the site_chrome context processor.
    """
    return {
        "theme_color": THEME_COLOR,
        "fonts_url": FONTS_URL,
        "favicons": FAVICONS,
        "apple_touch_icon": APPLE_TOUCH_ICON,
        "logo_url": cdn_url(LOGO),
        "logo_alt": LOGO_ALT,
    }
