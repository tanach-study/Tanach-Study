# Go further: curated links (draft)

`alex-israel-and-har-etzion.csv` is for `manage.py import_external_links` (run `seed_external_resources` first). Every row is a **draft**: it is not shown until someone publishes it (admin, or `status=published` in the CSV).

- **`alex-israel-podcast`**: R. Alex Israel's *The Tanakh Podcast*, one row per perek of Nach it covers (740 perakim; Isaiah 1 and II Kings 25 have no episode yet), plus the five introductions (Yehoshua, Tehillim, Mishlei, Iyov, Shir HaShirim) as sefer-level rows. The episode list, titles and descriptions come from the show's public RSS feed (https://anchor.fm/s/c4d936e4/podcast/rss); the synopsis is the first one or two sentences of the episode's own description. A shiur on two perakim (Isaiah 2-3) is listed under both. D-8/D-9/D-10/D-30 still decide whether the site may do more than link.
- **`har-etzion`**: one sefer-level row per book that Yeshivat Har Etzion's Virtual Beit Midrash has an English page for (22 pages, under https://www.etzion.org.il/en/tanakh/).
- **Not included:** Yeshivat Birkat Moshe. Its site (birkatmoshe.org.il) did not answer on 8 Dec 2026 (TLS error, then 502), so no URL could be checked, and its shiurim are in Hebrew.

How it was checked on 8 Dec 2026: every episode URL (744) and every Har Etzion URL (22) was fetched and returned 200 (a made-up episode address returns 404, so a 200 means the page exists). The episode links are the page each one redirects to (`creators.spotify.com`). Links go stale: run `manage.py check_media_links` (or the link checker) before publishing.

```bash
uv run python manage.py seed_external_resources
uv run python manage.py import_external_links tssite/content/data/go-further/alex-israel-and-har-etzion.csv --dry-run
```
