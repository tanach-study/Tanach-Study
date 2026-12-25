// Run with: node --test web/jstests/
const test = require('node:test');
const assert = require('node:assert');
const prefs = require('../static/web/js/text-prefs.js');

test('no saved record gives the defaults: nikud on, teamim off, pasuk by pasuk', () => {
  assert.deepStrictEqual(prefs.parse(null), { nikud: true, teamim: false, layout: 'pasuk' });
  assert.deepStrictEqual(prefs.parse(''), prefs.defaults());
});

test('a saved record round-trips', () => {
  const saved = { nikud: false, teamim: true, layout: 'perek' };
  assert.deepStrictEqual(prefs.parse(prefs.serialize(saved)), saved);
});

test('a record saved before layouts existed keeps its marks and gets the default layout', () => {
  assert.deepStrictEqual(prefs.parse('{"nikud":true,"teamim":true}'), { nikud: true, teamim: true, layout: 'pasuk' });
});

test('a bad field keeps its default and leaves the others alone', () => {
  assert.deepStrictEqual(prefs.parse('{"nikud":false,"layout":"columns"}'), { nikud: false, teamim: false, layout: 'pasuk' });
  assert.deepStrictEqual(prefs.parse('{"teamim":"yes","layout":"perek"}'), { nikud: true, teamim: false, layout: 'perek' });
  for (const bad of ['not json', '[]', '"perek"', '42', 'null', '{"layout":1}', '{"layout":"__proto__"}']) {
    assert.deepStrictEqual(prefs.parse(bad).layout, 'pasuk', bad);
  }
});

test('serialize writes only the known fields', () => {
  const written = JSON.parse(prefs.serialize({ nikud: true, teamim: false, layout: 'perek', extra: 'x' }));
  assert.deepStrictEqual(Object.keys(written).sort(), ['layout', 'nikud', 'teamim']);
});

test('shown takes off the marks the reader switched off and never a letter', () => {
  const verse = 'וַֽיְהִ֗י אַחֲרֵ֛י מ֥וֹת מֹשֶׁ֖ה';
  assert.strictEqual(prefs.shown(verse, { nikud: true, teamim: true }), verse);
  assert.strictEqual(prefs.shown(verse, { nikud: true, teamim: false }), 'וַיְהִי אַחֲרֵי מוֹת מֹשֶׁה');
  assert.strictEqual(prefs.shown(verse, { nikud: false, teamim: true }), 'ויהי אחרי מות משה');
  // A paseq between words leaves one space, not two
  assert.strictEqual(prefs.shown('א ׀ ב', { nikud: true, teamim: false }), 'א ב');
});
