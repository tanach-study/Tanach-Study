#!/usr/bin/env node
/*
 * Screenshot pages at three widths for the pixel diff.
 *
 *   node capture.cjs <baseUrl> <outDir> [path ...]
 *
 * Set WIDTHS=desktop,tablet,mobile (any subset) to capture fewer widths, e.g. to
 * run one process per width in parallel.
 *
 * Set LOCAL_ASSETS=<dir> to answer cdn.tanachstudy.com/assets/marketing/ requests
 * from files in <dir>/assets/marketing/ (for images not uploaded yet).
 *
 * With no paths it captures every URL in pages.json. Run it once against the
 * live Squarespace site (the frozen reference) and again against the Django
 * site, then run diff.cjs on the two directories.
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const WIDTHS = { desktop: 1440, tablet: 768, mobile: 390 };

function defaultPaths() {
  const data = JSON.parse(
    fs.readFileSync(path.join(__dirname, '../../web/data/marketing/pages.json'), 'utf8')
  );
  return Object.values(data).map((p) => p.path);
}

function slug(p) {
  return p === '/' ? 'home' : p.replace(/^\/|\/$/g, '').replace(/\//g, '__');
}

async function settle(page) {
  // Squarespace sets scroll-behavior: smooth, which would leave the page
  // mid-scroll (and its fixed header in the wrong place) when we screenshot.
  await page.addStyleTag({ content: 'html{scroll-behavior:auto!important}' });
  // Trigger lazy images and scroll animations, then wait for fonts.
  await page.evaluate(async () => {
    const step = Math.max(300, window.innerHeight / 2);
    for (let y = 0; y < document.body.scrollHeight; y += step) {
      window.scrollTo({ top: y, behavior: 'instant' });
      await new Promise((r) => setTimeout(r, 120));
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
    await document.fonts.ready;
  });
  await page.waitForLoadState('networkidle').catch(() => {});
  await page.waitForTimeout(500);
}

(async () => {
  const [base, out, ...paths] = process.argv.slice(2);
  if (!base || !out) {
    console.error('usage: capture.cjs <baseUrl> <outDir> [path ...]');
    process.exit(2);
  }
  const list = paths.length ? paths : defaultPaths();
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const only = (process.env.WIDTHS || Object.keys(WIDTHS).join(',')).split(',');
  for (const [name, width] of Object.entries(WIDTHS).filter(([n]) => only.includes(n))) {
    const context = await browser.newContext({
      viewport: { width, height: 900 },
      deviceScaleFactor: 1,
      reducedMotion: 'reduce',
    });
    if (process.env.LOCAL_ASSETS) {
      await context.route('https://cdn.tanachstudy.com/assets/marketing/*', (route) => {
        const f = path.join(process.env.LOCAL_ASSETS, new URL(route.request().url()).pathname);
        if (fs.existsSync(f)) return route.fulfill({ body: fs.readFileSync(f) });
        return route.continue();
      });
    }
    for (const p of list) {
      const page = await context.newPage();
      // Squarespace's own paths have no trailing slash; ours do. Use ours.
      const url = base.replace(/\/$/, '') + p;
      try {
        await page.goto(url, { waitUntil: 'networkidle', timeout: 60000 });
        await settle(page);
        await page.addStyleTag({
          content: '*{animation:none!important;transition:none!important;caret-color:transparent!important}',
        });
        await page.screenshot({ path: path.join(out, `${slug(p)}.${name}.png`), fullPage: true });
        console.log('captured', name, p);
      } catch (e) {
        console.error('FAILED', name, p, e.message.split('\n')[0]);
      }
      await page.close();
    }
    await context.close();
  }
  await browser.close();
})();
