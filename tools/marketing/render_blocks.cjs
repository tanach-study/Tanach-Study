#!/usr/bin/env node
/*
 * Print the rendered HTML of Squarespace components that build themselves in
 * the browser (forms, blog lists, event lists); their server HTML is empty.
 *
 *   node render_blocks.cjs <url> <definition-name> [...]
 *
 * Output: JSON {blocks: [{name, html}], styles: [css text], links: [stylesheet
 * URLs]}. blocks are in page
 * order, html being the inside of each block's .sqs-block-content; styles are
 * the CSS the components inject at run time. Used by build_pages.py.
 */
const { chromium } = require('playwright');

(async () => {
  const [url, ...names] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(url, { waitUntil: 'networkidle', timeout: 60000 }).catch(() => {});
  await page.evaluate(async () => {
    document.documentElement.style.scrollBehavior = 'auto';
    for (let y = 0; y < document.body.scrollHeight; y += 500) {
      window.scrollTo({ top: y, behavior: 'instant' });
      await new Promise((r) => setTimeout(r, 120));
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  });
  await page.waitForTimeout(1500);
  const blocks = await page.evaluate((names) => {
    return [...document.querySelectorAll('[data-definition-name]')]
      .filter((e) => names.includes(e.dataset.definitionName))
      .map((e) => ({
        name: e.dataset.definitionName,
        html: (e.querySelector('.sqs-block-content') || e).innerHTML,
      }));
  }, names);
  // Components inject CSS with insertRule, which leaves the <style> text empty;
  // read the rules back from the stylesheet objects instead.
  const styles = await page.evaluate(() =>
    [...document.styleSheets]
      .filter((sh) => sh.ownerNode && sh.ownerNode.tagName === 'STYLE' && !sh.ownerNode.textContent.trim())
      .map((sh) => [...sh.cssRules].map((r) => r.cssText).join('\n'))
      .filter(Boolean)
  );
  const links = await page.evaluate(() =>
    [...document.querySelectorAll('link[rel=stylesheet]')].map((l) => l.href)
  );
  console.log(JSON.stringify({ blocks, styles, links }));
  await browser.close();
})();
