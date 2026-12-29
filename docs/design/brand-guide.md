# Brand guide

The Tanach Study brand guide, version 1.0 (December 2026, draft for review), is
[brand-guide.pdf](brand-guide.pdf). This page repeats the values code needs, so they
can be searched and quoted; the PDF is the source when the two differ.

## The logo

A geometric ת (tav) on a rounded teal tile, with a gold dagesh. The tav is the first
letter of תנ״ך and תורה and the last of the alphabet ("from א to ת").

- Construction: one monoline stroke, 21 units on a 200 grid, round caps and joins;
  tile corner radius 46; dagesh radius 9.5; the mark stays inside 66% of the tile.
- Six versions: horizontal with Hebrew (primary), horizontal without Hebrew,
  stacked with and without Hebrew, icon, and mark or wordmark alone. Each comes in
  full colour on light, full colour on dark, one-colour black and one-colour white.
- Clear space: half the tile's height on every side.
- Minimum sizes: horizontal with Hebrew 180 px, without Hebrew 130 px, stacked 90 px,
  wordmark 150 px, icon 32 px. Below 24 px the favicon drops the dagesh.
- Full colour only on cream, white or the dark ground; one-colour elsewhere.
- Use the supplied files: never redraw, retype, recolour, stretch, rotate or add
  effects. The wordmark is outlined Manrope.
- Website header: logo without Hebrew, 52 px tall.

## Colour

| Name | Hex | Use |
| --- | --- | --- |
| Tanach teal | `#00748D` | Primary: mark tile, buttons, links |
| Ink | `#2B2118` | Text, one-colour logo |
| Cream | `#F6EFE0` | Page background |
| Gold | `#B8893B` | Hebrew line, accents (large text and logo only on cream) |
| Spark gold | `#F4D58A` | The dagesh |
| Bright teal | `#009FC1` | Accent: charts, links on dark |
| Card cream | `#FBF7EC` | Cards, inputs |
| Charcoal | `#414041` | Headings on cream |
| Night | `#15120F` | Dark-mode ground |
| Dark card | `#2A241E` | Dark-mode cards |
| Line | `#E3D8C2` | Borders, dividers |

Contrast: cream on teal 4.7:1, ink on cream 13.8:1, teal on cream 4.7:1, gold on
cream 2.7:1 (large text and logo only), cream on night 16.3:1.

## Type

All free Google Fonts.

- **Manrope Bold**: the wordmark (always the outlined file) and big numbers.
- **Poppins SemiBold**: headings and buttons. Display 56/64, heading 32/40.
- **Source Sans 3**: body (18/27), captions (14/20), forms; Regular 400 and SemiBold 600.
- **Heebo SemiBold**: Hebrew interface, program names, the logo's Hebrew line.
- **Frank Ruhl Libre**: pesukim and long Hebrew text with niqqud.

Hebrew is set about 1.25 times larger than the English beside it, and never in a
fallback system font.

## Programs

Tanach Study is the master brand; each program is "a Tanach Study program", with the
same tile and tav in its own accent colour. Parasha Plus swaps the gold dot for a gold +.

| Program | Hebrew | Accent | Cream on accent |
| --- | --- | --- | --- |
| Tanach Study | תנ״ך | `#00748D` | 4.7:1 |
| Sefer Study | ספר | `#2E6DB4` | 4.6:1 |
| Parasha Study | פרשה | `#2E6B4F` | 5.5:1 |
| Parasha Plus | פרשה פלוס | `#2E6B4F` | 5.5:1 |
| Mishna Study | משנה | `#A4343A` | 5.9:1 |
| Talmud Study (Daf Yomi) | תלמוד | `#B8741A` | 3.3:1 |
| Tehillim Study | תהילים | `#6B3A8C` | 7.0:1 |
| Emunah Study | אמונה | `#C9554F` | 3.7:1 |

The accent colours the tile and the second word of the name ("Study", or "Plus"),
never the Hebrew line (always gold) or body text. The PDF shows lighter accents for
dark backgrounds.

## Applications

- Favicons: `favicon.ico` (16/32/48), `favicon.svg`, 16/32/48 PNGs,
  `apple-touch-icon.png` (180), Android 192/512, maskable 192/512, and a web manifest.
  The store icon is a 1024 px full-bleed square.
- Social avatars: circle-safe, on teal, cream or dark.
- YouTube thumbnails: 1280×720, white one-colour logo bottom left.
- Podcast covers: square, 3000×3000.
- WhatsApp, YouTube and podcast art: the Hebrew title leads; one teal, gold or
  program-colour ground, never a stock photo behind text; the logo in a corner in
  cream or white one-colour.
- Supporting motifs (never replacing the logo): three arches for Torah, Nevi'im and
  Ketuvim; a sound line for audio; an open book for the library and Read along.
  The old shared-letter S/T/U wordmarks are retired.

## Voice

Warm, never preachy; plain English with Hebrew in Hebrew script; short and concrete;
Sephardic first; free, and proud of it ("Free, as always.", one calm donation line in
the footer).

### Tagline

The tagline is both lines together, English first with the Hebrew beside it:

> Word by word. Pasuk by pasuk. מאל״ף ועד תי״ו

- The Hebrew is always in Hebrew script, in Heebo SemiBold (`lang="he"`, `dir="rtl"`),
  about 1.25 times the English, in gold, with the gershayim (״) exactly as written.
  When there is no room for both on one line, the Hebrew goes on its own line under
  the English; neither half is broken.
- It appears under the logo in the home page hero and beside the logo in the
  footer. The home page's meta and social description open with the English line.
- Program pages keep their own taglines, which describe each program.
- The text lives in `web/brand.py` (`TAGLINE`) and is drawn by
  `web/templates/web/partials/tagline.html`; change it there, never retype it.

## Files

The PDF lists a logo package (`tanach-study-logo-package.zip`: SVGs, PNGs, favicons,
social, programs and motifs). It is not in this repository; its images belong on the
CDN under `assets/`.
