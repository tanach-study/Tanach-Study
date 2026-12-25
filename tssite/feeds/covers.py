"""Where each podcast feed's cover art lives on the CDN.

The covers are 3000x3000 JPEGs (Apple Podcasts takes 1400 to 3000 pixels, square),
made by `scripts/brand/generate.mjs` from the brand guide's logo package and
uploaded by hand. Podcast apps cache artwork by URL, so a redesigned cover gets a new
file name (bump the version) rather than replacing the old file.
"""

COVERS: dict[str, str] = {
    "tanach-study": "assets/podcast/tanach-study-cover-v1.jpg",
    "parasha-study": "assets/podcast/parasha-study-cover-v1.jpg",
    "parasha-plus-study": "assets/podcast/parasha-plus-study-cover-v1.jpg",
    "mishna-study": "assets/podcast/mishna-study-cover-v1.jpg",
}
