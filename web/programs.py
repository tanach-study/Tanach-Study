"""The study programs and their color themes.

Ported from src/app-context.js in the Gatsby site.
"""

PROGRAMS: dict[str, dict[str, str]] = {
    "tanachstudy": {
        "main_color": "#00748D",
        "secondary_color": "#E5F3F7",
        "tertiary_color": "#039BE5",
        "complementary_color": "#FFB023",
        "logo": "https://cdn.tanachstudy.com/assets/images/logo.png",
        "link_prefix": "tanach-study",
        "background_class": "tsblue",
        "text_class": "tsblue-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/tanach-study/id930200652",
    },
    "mishnastudy": {
        "main_color": "#950010",
        "secondary_color": "#F2E1E2",
        "tertiary_color": "#D33447",
        "complementary_color": "#2AAD5F",
        "logo": "https://cdn.tanachstudy.com/assets/images/mishna-study-logo.png",
        "link_prefix": "mishna-study",
        "background_class": "msred",
        "text_class": "msred-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/mishna-study/id1458633885",
    },
    "haftarastudy": {
        "main_color": "#EE5A24",
        "secondary_color": "#FFE6C4",
        "tertiary_color": "#FFA18B",
        "complementary_color": "#AC3019",
        "logo": "https://cdn.tanachstudy.com/assets/images/haftara-study-logo.png",
        "link_prefix": "haftara-study",
        "background_class": "hsorange",
        "text_class": "hsorange-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/tanach-study/id930200652",
    },
    "parashastudy": {
        "main_color": "#127E36",
        "secondary_color": "#E4F0E5",
        "tertiary_color": "#45AA67",
        "complementary_color": "#AC3019",
        "logo": "https://cdn.tanachstudy.com/assets/images/parasha-study-logo.png",
        "link_prefix": "parasha-study",
        "background_class": "psgreen",
        "text_class": "psgreen-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/parasha-study/id1459797702",
    },
    "parashastudyplus": {
        "main_color": "#00806f",
        "secondary_color": "#E4F0E5",
        "tertiary_color": "#45AA67",
        "complementary_color": "#AC3019",
        "logo": "https://cdn.tanachstudy.com/assets/images/parasha-study-plus-logo.png",
        "link_prefix": "parasha-plus-study",
        "background_class": "psplusgreen",
        "text_class": "psplusgreen-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/parasha-study-plus/id1483716454",
    },
    "moadimstudy": {
        "main_color": "#EEDA22",
        "secondary_color": "#FBF7D0",
        "tertiary_color": "#FFE700",
        "complementary_color": "#5823A2",
        "logo": "https://cdn.tanachstudy.com/assets/images/moadim-study-logo.png",
        "link_prefix": "moadim-study",
        "background_class": "moadimyellow",
        "text_class": "moadimyellow-text",
        "podcast_url": "https://podcasts.apple.com/us/podcast/tanach-study/id930200652",
    },
}

DEFAULT_PROGRAM = "tanachstudy"


def get_program(key: str = DEFAULT_PROGRAM) -> dict[str, str]:
    """Return a program's theme, plus its main color as an "r, g, b" string."""
    program = dict(PROGRAMS[key])
    hex_color = program["main_color"].lstrip("#")
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    program["key"] = key
    program["main_rgb"] = f"{r}, {g}, {b}"
    return program
