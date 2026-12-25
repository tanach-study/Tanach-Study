// Make the brand images that live on the CDN, from the Tanach Study logo package:
// the 3000x3000 podcast cover of each feed, and samples of the YouTube thumbnail
// and WhatsApp daily card templates. Writes them, the package's ready-made social
// files and a manifest of where each one is uploaded, into --out.
//
// The app never runs this; run it by hand when the covers change (bump
// BRAND_PREFIX in templates.mjs and the paths in tssite/feeds/covers.py together).
// It renders with Playwright's Chromium and loads the brand fonts from Google Fonts.
// Install Playwright into an empty folder outside the repository, then:
//
//   mkdir /tmp/pw && cd /tmp/pw && npm init -y && npm install playwright && npx playwright install chromium
//   node scripts/brand/generate.mjs --modules /tmp/pw --package ~/Downloads/Tanach-Study-Logo-Package --out /tmp/brand-out
//
// For a real thumbnail or card, pass the text: --eyebrow "Shoftim 6" --hebrew "גדעון"
// --english "The winepress and the angel" (and --only thumbnail or --only whatsapp).
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

import { BRAND_PREFIX, coverHtml, coverPath, PODCASTS, thumbnailHtml, whatsappHtml } from "./templates.mjs";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, arg, i, all) => {
    if (arg.startsWith("--")) pairs.push([arg.slice(2), all[i + 1]]);
    return pairs;
  }, []),
);
if (!args.package || !args.out) {
  console.error("usage: generate.mjs --package <logo package folder> --out <folder> [--modules <folder>]");
  process.exit(2);
}
const pkg = resolve(args.package);
const out = resolve(args.out);
const only = args.only;
const want = (kind) => !only || only === kind;

const read = (...parts) => {
  const path = join(pkg, ...parts);
  if (!existsSync(path)) throw new Error(`not in the logo package: ${path}`);
  return readFileSync(path, "utf8");
};

const require = createRequire(args.modules ? join(resolve(args.modules), "x.js") : import.meta.url);
const { chromium } = require("playwright");

const browser = await chromium.launch();
const manifest = [];

async function render(html, width, height, file, type) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
  await page.setContent(html, { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  const path = join(out, file);
  mkdirSync(join(path, ".."), { recursive: true });
  await page.screenshot(type === "jpeg" ? { path, type, quality: 92 } : { path, type });
  await page.close();
  return path;
}

function record(file, cdn, use) {
  manifest.push({ file, cdn, use });
  console.log(`${file}${cdn ? `  ->  ${cdn}` : ""}`);
}

if (want("covers")) {
  for (const podcast of PODCASTS) {
    const icon = read("divisions", podcast.division, `${podcast.division}_icon_color-on-light.svg`);
    const file = coverPath(podcast.slug);
    await render(coverHtml(podcast, icon), 3000, 3000, file, "jpeg");
    record(file, file, `Podcast cover of /feeds/podcast/${podcast.slug}`);
  }
}

const sample = (key, fallback) => args[key] ?? fallback;
const isSample = !args.hebrew;
const tag = isSample ? " · Sample" : "";

if (want("thumbnail")) {
  const html = thumbnailHtml(
    {
      eyebrow: sample("eyebrow", "Shoftim 6") + tag,
      hebrew: sample("hebrew", "גדעון"),
      english: sample("english", "The winepress and the angel"),
    },
    read("svg", "tanach-study_horizontal-nohebrew_white.svg"),
    read("svg", "tanach-study_mark_white.svg"),
  );
  const file = isSample ? "templates/youtube-thumbnail-sample.png" : "youtube-thumbnail.png";
  await render(html, 1280, 720, file, "png");
  record(file, null, "YouTube thumbnail, 1280x720 (upload to YouTube, not the CDN)");
}

if (want("whatsapp")) {
  const html = whatsappHtml(
    {
      eyebrow: "Today" + tag,
      hebrew: sample("hebrew", "שופטים ו׳"),
      english: sample("english", "Shoftim 6 · 12 min"),
      button: "Listen now",
    },
    read("svg", "tanach-study_horizontal-nohebrew_color-on-light.svg"),
    read("svg", "tanach-study_mark_color-on-light.svg"),
  );
  const file = isSample ? "templates/whatsapp-daily-card-sample.png" : "whatsapp-daily-card.png";
  await render(html, 1080, 1080, file, "png");
  record(file, null, "WhatsApp daily message card, 1080x1080 (post in the channel)");
}

await browser.close();

if (!only) {
  // The package already has these; they go on the CDN beside the rest of the
  // package, so one folder holds everything to upload.
  const social = [
    ["avatar-1080-teal.png", "YouTube and WhatsApp channel avatar (circle-safe, on teal)"],
    ["avatar-1080-cream.png", "Instagram avatar (circle-safe, on cream)"],
    ["avatar-1080-dark.png", "Facebook and X avatar (circle-safe, on dark)"],
    ["youtube-banner-2560x1440-cream.png", "YouTube channel banner"],
    ["youtube-banner-2560x1440-dark.png", "YouTube channel banner, dark alternative"],
    ["facebook-cover-1640x624-cream.png", "Facebook cover"],
  ];
  for (const [name, use] of social) {
    const file = `${BRAND_PREFIX}/social/${name}`;
    mkdirSync(join(out, BRAND_PREFIX, "social"), { recursive: true });
    copyFileSync(join(pkg, "social", name), join(out, file));
    record(file, file, use);
  }
}

writeFileSync(join(out, "manifest.json"), `${JSON.stringify(manifest, null, 2)}\n`);
