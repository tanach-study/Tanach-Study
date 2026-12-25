// Run with: node --test web/jstests/
// The pages scripts/brand/generate.mjs renders into the podcast covers and the
// YouTube and WhatsApp templates.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

const load = () =>
  import(pathToFileURL(path.join(__dirname, '../../scripts/brand/templates.mjs')).href);

// A program icon as the logo package ships it: a tile with the tav and dagesh on it.
const ICON =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="200" height="200">' +
  '<rect width="200" height="200" rx="46" fill="#A4343A"/>' +
  '<g><path d="M58 62 H126"/><circle cx="112" cy="110" r="9.5" fill="#F4D58A"/></g></svg>';

test('markFromIcon drops the tile and keeps the mark as supplied', async () => {
  const { markFromIcon } = await load();
  const mark = markFromIcon(ICON);
  assert.ok(!mark.includes('<rect'));
  assert.ok(mark.includes('<path d="M58 62 H126"/><circle cx="112" cy="110" r="9.5" fill="#F4D58A"/>'));
  assert.ok(mark.startsWith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"'));
});

test('markFromIcon refuses a file that is not a one-tile icon', async () => {
  const { markFromIcon } = await load();
  assert.throws(() => markFromIcon('<svg><path d="M0 0"/></svg>'), /one tile/);
  assert.throws(() => markFromIcon('<svg><rect/><rect/></svg>'), /one tile/);
});

test('every podcast cover path is the one its feed points at', async () => {
  const { PODCASTS, coverPath } = await load();
  const covers = fs.readFileSync(path.join(__dirname, '../../tssite/feeds/covers.py'), 'utf8');
  assert.deepStrictEqual(
    PODCASTS.map((p) => p.slug).sort(),
    ['mishna-study', 'parasha-plus-study', 'parasha-study', 'tanach-study'],
  );
  for (const podcast of PODCASTS) {
    assert.ok(
      covers.includes(`"${podcast.slug}": "${coverPath(podcast.slug)}"`),
      `${podcast.slug} cover is not ${coverPath(podcast.slug)} in covers.py`,
    );
  }
});

test('a cover is the program accent with its two-word name, at 3000 px', async () => {
  const { PODCASTS, coverHtml } = await load();
  const plus = PODCASTS.find((p) => p.slug === 'parasha-plus-study');
  const html = coverHtml(plus, ICON);
  assert.match(html, /width: 3000px; height: 3000px/);
  assert.match(html, /background: #2E6B4F/);
  assert.match(html, /<span class="first">Parasha<\/span><span class="second">Plus<\/span>/);
  assert.ok(!html.includes('<rect'));
});

test('template text is escaped', async () => {
  const { thumbnailHtml } = await load();
  const html = thumbnailHtml({ eyebrow: 'a<b', hebrew: 'גדעון', english: '"x" & y' }, ICON, ICON);
  assert.ok(html.includes('a&lt;b'));
  assert.ok(html.includes('&quot;x&quot; &amp; y'));
  assert.ok(html.includes('<h1 lang="he" dir="rtl">גדעון</h1>'));
});
