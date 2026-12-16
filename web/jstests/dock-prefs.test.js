// Run with: node --test web/jstests/
const test = require('node:test');
const assert = require('node:assert');
const prefs = require('../static/web/js/dock-prefs.js');

function fakeStorage() {
  const data = new Map();
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => { data.set(key, String(value)); },
    removeItem: (key) => { data.delete(key); }
  };
}

test('speed defaults to 1 and round-trips an offered speed', () => {
  const s = fakeStorage();
  assert.strictEqual(prefs.readSpeed(s), 1);
  assert.strictEqual(prefs.writeSpeed(s, 1.5), true);
  assert.strictEqual(prefs.readSpeed(s), 1.5);
});

test('a speed that is not offered is refused on write and deleted on read', () => {
  const s = fakeStorage();
  assert.strictEqual(prefs.writeSpeed(s, 3), false);
  assert.strictEqual(s.data.size, 0);
  for (const bad of ['3', '0', '-1', 'abc', '1.5x', '', 'NaN', '1e0', '{"a":1}']) {
    s.setItem(prefs.SPEED_KEY, bad);
    assert.strictEqual(prefs.readSpeed(s), 1, bad);
    assert.strictEqual(s.data.has(prefs.SPEED_KEY), false, bad);
  }
});

test('speed storage that throws or is missing is ignored', () => {
  const broken = { getItem() { throw new Error('x'); }, setItem() { throw new Error('x'); }, removeItem() { throw new Error('x'); } };
  assert.strictEqual(prefs.readSpeed(broken), 1);
  assert.strictEqual(prefs.writeSpeed(broken, 2), true);
  assert.strictEqual(prefs.readSpeed(null), 1);
});
