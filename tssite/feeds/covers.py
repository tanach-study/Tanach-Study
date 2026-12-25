"""Where each podcast feed's cover art lives on the CDN.

The covers are 3000x3000 JPEGs (Apple Podcasts takes 1400 to 3000 pixels, square),
made by `scripts/brand/generate.mjs` from the brand guide's logo package and
uploaded by hand. They sit with the rest of the brand files under the CDN's
`assets/brand/v<n>/` prefix (`BRAND_DIR` in `web/brand.py`, which the feeds cannot
import); a new version changes both. Podcast apps cache artwork by URL, so a redesigned cover
goes under a new version prefix rather than replacing the old file.
"""

COVERS: dict[str, str] = {
    "tanach-study": "assets/brand/v1/podcast/tanach-study-cover.jpg",
    "parasha-study": "assets/brand/v1/podcast/parasha-study-cover.jpg",
    "parasha-plus-study": "assets/brand/v1/podcast/parasha-plus-study-cover.jpg",
    "mishna-study": "assets/brand/v1/podcast/mishna-study-cover.jpg",
}
