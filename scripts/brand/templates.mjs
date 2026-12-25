// The pages that scripts/brand/generate.mjs renders into images: podcast covers,
// YouTube thumbnails and the WhatsApp daily card, laid out as in the brand guide
// (docs/design/brand-guide.md, "Applications"; the PDF's page 12).
//
// Everything here is pure (strings in, HTML out) so it can be tested without a
// browser. The logo artwork always comes from the logo package's own SVG files,
// never redrawn: `markFromIcon` takes a program icon file and drops only its tile.

// Colours and type from the brand guide.
export const COLOURS = {
  teal: "#00748D",
  ink: "#2B2118",
  cream: "#F6EFE0",
  spark: "#F4D58A",
  cardCream: "#FBF7EC",
};

const FONTS =
  "https://fonts.googleapis.com/css2?family=Heebo:wght@600;700" +
  "&family=Manrope:wght@700&family=Poppins:wght@600" +
  "&family=Source+Sans+3:wght@400;600&display=block";

// The programs with a podcast feed. `slug` is the feed's slug (tssite/feeds/covers.py),
// `division` the folder in the logo package's divisions/, and the name is split
// into the two words the guide colours differently.
export const PODCASTS = [
  { slug: "tanach-study", division: "tanach", first: "Tanach", second: "Study", accent: "#00748D" },
  { slug: "parasha-study", division: "parasha", first: "Parasha", second: "Study", accent: "#2E6B4F" },
  { slug: "parasha-plus-study", division: "parashaplus", first: "Parasha", second: "Plus", accent: "#2E6B4F" },
  { slug: "mishna-study", division: "mishna", first: "Mishna", second: "Study", accent: "#A4343A" },
];

// Every brand file on the CDN is under this prefix, the logo package's files in its
// own folder names (svg/, favicons/, divisions/, social/) and the covers in podcast/.
export const BRAND_PREFIX = "assets/brand/v1";

// The CDN path a podcast's cover is uploaded to; it must match tssite/feeds/covers.py.
export function coverPath(slug) {
  return `${BRAND_PREFIX}/podcast/${slug}-cover.jpg`;
}

const escape = (text) =>
  String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// A program icon (a rounded tile with the tav on it) without its tile: the same
// SVG, viewBox and mark, with the tile's <rect> removed, so the mark can sit on a
// full-bleed ground of the same colour.
export function markFromIcon(iconSvg) {
  const tiles = iconSvg.match(/<rect\b[^>]*\/>/g) ?? [];
  if (tiles.length !== 1) {
    throw new Error(`expected one tile <rect> in the icon, found ${tiles.length}`);
  }
  return iconSvg.replace(tiles[0], "");
}

// Size an SVG file to its box, whatever width and height the file says.
function fitted(svg, style) {
  return svg.replace(/<svg\b([^>]*)>/, (_, attrs) => {
    const rest = attrs.replace(/\s(width|height|style)="[^"]*"/g, "");
    return `<svg${rest} style="${style}">`;
  });
}

function page(width, height, body, css) {
  return `<!DOCTYPE html>
<html><head><meta charset="utf-8">
<link rel="stylesheet" href="${FONTS}">
<style>
  * { margin: 0; box-sizing: border-box; }
  html, body { width: ${width}px; height: ${height}px; overflow: hidden; }
  body { position: relative; -webkit-font-smoothing: antialiased; }
  ${css}
</style></head><body>${body}</body></html>`;
}

// A podcast cover, `size` pixels square: the program's accent as the ground, the
// tav (cream, with the gold dagesh or Parasha Plus's gold +) and the name below it,
// first word cream and second word spark gold, in Manrope Bold.
export function coverHtml(podcast, iconSvg, size = 3000) {
  const u = size / 100;
  const mark = fitted(markFromIcon(iconSvg), `width:${60 * u}px;height:${60 * u}px;display:block`);
  return page(
    size,
    size,
    `<main>
      <div class="mark">${mark}</div>
      <h1><span class="first">${escape(podcast.first)}</span><span class="second">${escape(podcast.second)}</span></h1>
    </main>`,
    `body { background: ${podcast.accent}; }
     main { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; }
     .mark { margin-top: ${3 * u}px; }
     h1 { margin-top: ${-2 * u}px; font: 700 ${12.5 * u}px/1.02 Manrope, sans-serif; letter-spacing: -0.01em;
          text-align: center; display: flex; flex-direction: column; }
     .first { color: ${COLOURS.cream}; }
     .second { color: ${COLOURS.spark}; }`,
  );
}

// A YouTube thumbnail, 1280x720: teal ground, the Hebrew title leading, the English
// title under it, a large faint tav at the right and the white one-colour logo
// bottom left.
export function thumbnailHtml({ eyebrow, hebrew, english }, logoWhiteSvg, markWhiteSvg) {
  const logo = fitted(logoWhiteSvg, "height:52px;width:auto;display:block");
  const mark = fitted(markWhiteSvg, "width:620px;height:auto;display:block");
  return page(
    1280,
    720,
    `<div class="motif">${mark}</div>
     <main>
       <p class="eyebrow">${escape(eyebrow)}</p>
       <h1 lang="he" dir="rtl">${escape(hebrew)}</h1>
       <h2>${escape(english)}</h2>
     </main>
     <div class="logo">${logo}</div>`,
    `body { background: ${COLOURS.teal}; color: ${COLOURS.cream}; }
     .motif { position: absolute; right: -60px; top: 40px; opacity: 0.14; }
     main { position: absolute; left: 64px; top: 56px; right: 300px; }
     .eyebrow { font: 600 22px/1 "Source Sans 3", sans-serif; letter-spacing: 0.16em;
                text-transform: uppercase; color: ${COLOURS.spark}; }
     h1 { margin-top: 22px; font: 700 190px/1 Heebo, sans-serif; text-align: left; }
     h2 { margin-top: 26px; font: 600 54px/1.15 Poppins, sans-serif; }
     .logo { position: absolute; left: 64px; bottom: 56px; }`,
  );
}

// The WhatsApp daily message card, 1080x1080: a cream card with the full-colour
// logo, the day's perek in Hebrew (leading) and English, and a "Listen now" button.
export function whatsappHtml({ eyebrow, hebrew, english, button }, logoSvg, markSvg) {
  const logo = fitted(logoSvg, "height:84px;width:auto;display:block");
  const mark = fitted(markSvg, "width:560px;height:auto;display:block");
  return page(
    1080,
    1080,
    `<div class="motif">${mark}</div>
     <main>
       <div class="logo">${logo}</div>
       <p class="eyebrow">${escape(eyebrow)}</p>
       <h1 lang="he" dir="rtl">${escape(hebrew)}</h1>
       <h2>${escape(english)}</h2>
       <p class="button">▶&#xFE0E; ${escape(button)}</p>
     </main>`,
    `body { background: ${COLOURS.cream}; color: ${COLOURS.ink}; }
     .motif { position: absolute; right: -40px; bottom: -40px; opacity: 0.16; }
     main { position: absolute; inset: 96px; }
     .eyebrow { margin-top: 150px; font: 600 30px/1 "Source Sans 3", sans-serif; letter-spacing: 0.16em;
                text-transform: uppercase; color: ${COLOURS.teal}; }
     h1 { margin-top: 28px; font: 700 200px/1 Heebo, sans-serif; color: ${COLOURS.teal}; text-align: left; }
     h2 { margin-top: 28px; font: 600 56px/1.2 Poppins, sans-serif; }
     .button { display: inline-block; margin-top: 64px; padding: 26px 48px; border-radius: 16px;
               background: ${COLOURS.teal}; color: ${COLOURS.cream}; font: 600 40px/1 "Source Sans 3", sans-serif; }`,
  );
}
