// Run with: node --test web/jstests/
const test = require('node:test');
const assert = require('node:assert');
const resume = require('../static/web/js/dock-resume.js');

const NOW = 1_800_000_000_000; // this device's clock

test('asks about each recording once, digits only, at most 50', () => {
  assert.deepStrictEqual(resume.ids(['12', 12, '7', '', null, 'x1', '12']), ['12', '7']);
  const many = Array.from({ length: 80 }, (_, i) => String(i + 1));
  assert.strictEqual(resume.ids(many).length, resume.MAX_IDS);
  assert.strictEqual(resume.query(['3', '4']), '/accounts/position/?recordings=3,4');
  assert.strictEqual(resume.query([]), '');
  assert.strictEqual(resume.query(['abc']), '');
});

test('turns the server clock into an age, whatever this device\'s clock says', () => {
  // The server's clock is an hour behind this device; the place was saved 5 s ago
  const serverNow = NOW - 3600_000;
  const found = resume.places({
    now: serverNow,
    positions: { 9: { position: 872, duration: 1800, updated: serverNow - 5000 } }
  }, NOW);
  assert.deepStrictEqual(found, { 9: { position: 872, duration: 1800, at: NOW - 5000 } });
});

test('leaves out anything malformed', () => {
  assert.deepStrictEqual(resume.places(null, NOW), {});
  assert.deepStrictEqual(resume.places({ positions: {} }, NOW), {});
  assert.deepStrictEqual(resume.places({ now: NOW, positions: 'x' }, NOW), {});
  const found = resume.places({
    now: NOW,
    positions: {
      1: { position: -1, duration: 100, updated: NOW },
      2: { position: 50, duration: 0, updated: NOW },
      3: { position: 'a', duration: 100, updated: NOW },
      4: { position: 120, duration: 100, updated: NOW },
      x: { position: 10, duration: 100, updated: NOW },
      5: null,
      6: { position: 40, duration: 100, updated: NOW }
    }
  }, NOW);
  assert.deepStrictEqual(Object.keys(found), ['6']);
});

test('a place saved in the future counts as just now', () => {
  const found = resume.places({
    now: NOW, positions: { 1: { position: 40, duration: 100, updated: NOW + 9000 } }
  }, NOW);
  assert.strictEqual(found[1].at, NOW);
});

test('a recording the dock does not hold starts at the saved place, or the start', () => {
  assert.strictEqual(resume.startAt({ position: 872, duration: 1800, at: NOW }), 872);
  assert.strictEqual(resume.startAt(undefined), 0);
});

test('the server\'s place wins only when it is newer and somewhere else', () => {
  const phone = { position: 900, duration: 1800, at: NOW - 60_000 };
  // The laptop stopped at 300 an hour ago; the phone got to 900 a minute ago
  assert.strictEqual(resume.prefer(phone, NOW - 3600_000, 300), true);
  // The laptop's own place is newer
  assert.strictEqual(resume.prefer(phone, NOW - 1000, 300), false);
  // The server's copy of this device's own last save, a moment later
  assert.strictEqual(resume.prefer({ position: 300, duration: 1800, at: NOW - 59_000 },
    NOW - 60_000, 300), false);
  assert.strictEqual(resume.prefer({ position: 900, duration: 1800, at: NOW - 59_000 },
    NOW - 60_000, 300), false); // within the margin
  // Newer but the same place
  assert.strictEqual(resume.prefer({ position: 302, duration: 1800, at: NOW },
    NOW - 3600_000, 300), false);
  // Nothing to compare
  assert.strictEqual(resume.prefer(null, NOW, 300), false);
  assert.strictEqual(resume.prefer(phone, NaN, 300), false);
});
