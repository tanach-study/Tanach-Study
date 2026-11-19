#!/usr/bin/env node
/*
 * Compare two directories of screenshots made by capture.cjs.
 *
 *   node diff.cjs <referenceDir> <actualDir> [--max <percent>] [--out <diffDir>]
 *
 * Prints the share of differing pixels per page and width, and the height
 * difference. Exits 1 if any page is over --max (default 1.0 percent).
 * Needs: npm install (pngjs, pixelmatch).
 */
const fs = require('fs');
const path = require('path');
const { PNG } = require('pngjs');

(async () => {
  const { default: pixelmatch } = await import('pixelmatch');
  const args = process.argv.slice(2);
  const opt = (name, dflt) => {
    const i = args.indexOf(name);
    return i >= 0 ? args.splice(i, 2)[1] : dflt;
  };
  const max = parseFloat(opt('--max', '1.0'));
  const outDir = opt('--out', null);
  const [refDir, actDir] = args;
  if (!refDir || !actDir) {
    console.error('usage: diff.cjs <referenceDir> <actualDir> [--max pct] [--out dir]');
    process.exit(2);
  }
  if (outDir) fs.mkdirSync(outDir, { recursive: true });
  let failed = 0;
  const rows = [];
  for (const f of fs.readdirSync(refDir).filter((f) => f.endsWith('.png')).sort()) {
    const a = path.join(actDir, f);
    if (!fs.existsSync(a)) {
      rows.push([f, 'missing', '', '']);
      failed++;
      continue;
    }
    const r = PNG.sync.read(fs.readFileSync(path.join(refDir, f)));
    const s = PNG.sync.read(fs.readFileSync(a));
    const w = Math.max(r.width, s.width);
    const h = Math.max(r.height, s.height);
    // Compare in strips of rows so very tall pages do not need several
    // full-size copies in memory.
    const strip = (img, y0, y1) => {
      const o = Buffer.alloc((y1 - y0) * w * 4, 255);
      for (let y = y0; y < Math.min(y1, img.height); y++) {
        img.data.copy(o, (y - y0) * w * 4, y * img.width * 4, y * img.width * 4 + Math.min(w, img.width) * 4);
      }
      return o;
    };
    const keepDiff = outDir && w * h <= 40e6;
    const D = keepDiff ? new PNG({ width: w, height: h }) : null;
    let n = 0;
    for (let y0 = 0; y0 < h; y0 += 1000) {
      const y1 = Math.min(h, y0 + 1000);
      const out = D ? D.data.subarray(y0 * w * 4, y1 * w * 4) : null;
      n += pixelmatch(strip(r, y0, y1), strip(s, y0, y1), out, w, y1 - y0, { threshold: 0.1 });
    }
    const pct = (100 * n) / (w * h);
    rows.push([f, pct.toFixed(2) + '%', `${r.height}->${s.height}`, pct > max ? 'FAIL' : 'ok']);
    if (pct > max) failed++;
    if (pct > max && D) fs.writeFileSync(path.join(outDir, f), PNG.sync.write(D));
  }
  for (const r of rows) console.log(r.join('\t'));
  console.log(`\n${rows.length} compared, ${failed} over ${max}%`);
  process.exit(failed ? 1 : 0);
})();
