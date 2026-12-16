// Run with: node --test web/jstests/
const test = require('node:test');
const assert = require('node:assert');
const dp = require('../static/web/js/daily-parasha.js');

test('only israel names the Israel calendar; anything else is the diaspora', () => {
  assert.strictEqual(dp.calendarOf('israel'), 'israel');
  for (const other of ['diaspora', 'Israel', 'ISRAEL', '', null, undefined, 'x', 'israel ']) {
    assert.strictEqual(dp.calendarOf(other), 'diaspora', String(other));
  }
});

test('the query string keeps other parameters and sets calendar once', () => {
  assert.strictEqual(dp.searchWith('', 'israel'), '?calendar=israel');
  assert.strictEqual(dp.searchWith('?calendar=israel', 'diaspora'), '?calendar=diaspora');
  assert.strictEqual(dp.searchWith('?a=1&calendar=israel&b=2', 'diaspora'), '?a=1&calendar=diaspora&b=2');
  assert.strictEqual(dp.searchWith('?calendar=junk', 'junk'), '?calendar=diaspora');
});

function fakeDoc() {
  const panels = ['diaspora', 'israel'].map((name) => ({
    hidden: name !== 'diaspora',
    getAttribute: () => name
  }));
  return { panels, querySelectorAll: () => panels };
}

test('show reveals one panel and hides the other', () => {
  const doc = fakeDoc();
  dp.show(doc, 'israel');
  assert.deepStrictEqual(doc.panels.map((p) => p.hidden), [true, false]);
  dp.show(doc, 'diaspora');
  assert.deepStrictEqual(doc.panels.map((p) => p.hidden), [false, true]);
});

test('toggling shows the panel and updates the address without a reload or storage', () => {
  const doc = fakeDoc();
  const handlers = [];
  const inputs = ['diaspora', 'israel'].map(() => ({
    addEventListener: (type, fn) => handlers.push([type, fn])
  }));
  doc.querySelector = () => ({ querySelectorAll: () => inputs });
  const replaced = [];
  const win = {
    location: { pathname: '/parasha-study/daily/', search: '?calendar=diaspora', hash: '' },
    history: { replaceState: (...args) => replaced.push(args) }
  };
  dp.init(doc, win);
  assert.deepStrictEqual(handlers.map((h) => h[0]), ['change', 'change']);
  handlers[1][1]({ target: { value: 'israel' } });
  assert.deepStrictEqual(doc.panels.map((p) => p.hidden), [true, false]);
  assert.deepStrictEqual(replaced, [[null, '', '/parasha-study/daily/?calendar=israel']]);
});
