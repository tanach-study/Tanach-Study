// Run with: node --test web/jstests/
const test = require('node:test');
const assert = require('node:assert');
const store = require('../static/web/js/dock-store.js');

function fakeStorage() {
  const data = new Map();
  return {
    data,
    getItem: (key) => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => { data.set(key, String(value)); },
    removeItem: (key) => { data.delete(key); }
  };
}

const NOW = 1_800_000_000_000;
const fields = {
  src: 'https://cdn.tanachstudy.com/archives/Yehoshua/yehoshua-2.mp3',
  title: 'Sefer Yehoshua Perek 2',
  teacher: 'Mr. Eli Cabasso',
  recording: '12',
  pageUrl: '/tanach-study/perakim/yehoshua/2/',
  nextUrl: '/tanach-study/perakim/yehoshua/3/',
  position: 61.7,
  playing: true,
  owner: 'abc123xyz'
};

function good() {
  const storage = fakeStorage();
  store.write(storage, fields, NOW);
  return storage;
}

function stored(storage) {
  return JSON.parse(storage.getItem(store.KEY));
}

test('a write is one record under one fixed key', () => {
  const storage = fakeStorage();
  const record = store.write(storage, fields, NOW);
  assert.deepStrictEqual([...storage.data.keys()], ['ts.dock']);
  assert.strictEqual(record.v, 1);
  assert.strictEqual(record.position, 61); // whole seconds
  assert.deepStrictEqual(store.read(storage, NOW + 1000), stored(storage));
});

test('writing another recording overwrites the record; there is never a second key', () => {
  const storage = good();
  store.write(storage, { ...fields, src: 'https://cdn.tanachstudy.com/b.mp3', title: 'Other' }, NOW + 5000);
  assert.strictEqual(storage.data.size, 1);
  assert.strictEqual(stored(storage).title, 'Other');
});

test('the record has exactly the known fields', () => {
  const keys = Object.keys(stored(good())).sort();
  assert.deepStrictEqual(keys, ['advance', 'nextUrl', 'owner', 'pageUrl', 'playing', 'position',
    'recording', 'src', 'teacher', 'title', 'updatedAt', 'v']);
});

test('an invalid or stale value is deleted when it is read', () => {
  const bad = {
    'not JSON': () => '{nope',
    'JSON null': () => 'null',
    'an array': () => '[]',
    'wrong version': (r) => JSON.stringify({ ...r, v: 2 }),
    'unknown field': (r) => JSON.stringify({ ...r, extra: 1 }),
    'missing field': (r) => { const c = { ...r }; delete c.teacher; return JSON.stringify(c); },
    'src not http(s)': (r) => JSON.stringify({ ...r, src: 'javascript:alert(1)' }),
    'src not a URL': (r) => JSON.stringify({ ...r, src: 'not a url' }),
    'pageUrl off-site': (r) => JSON.stringify({ ...r, pageUrl: '//evil.example/' }),
    'pageUrl a script': (r) => JSON.stringify({ ...r, pageUrl: 'javascript:alert(1)' }),
    'nextUrl absolute': (r) => JSON.stringify({ ...r, nextUrl: 'https://evil.example/' }),
    'recording not digits': (r) => JSON.stringify({ ...r, recording: '1; drop' }),
    'negative position': (r) => JSON.stringify({ ...r, position: -1 }),
    'position not a number': (r) => JSON.stringify({ ...r, position: '5' }),
    'position beyond a day': (r) => JSON.stringify({ ...r, position: 100000 }),
    'playing not a boolean': (r) => JSON.stringify({ ...r, playing: 'yes' }),
    'bad owner': (r) => JSON.stringify({ ...r, owner: 'Not Valid!' }),
    'title too long': (r) => JSON.stringify({ ...r, title: 'x'.repeat(301) }),
    'older than a day': (r) => JSON.stringify({ ...r, updatedAt: NOW - store.MAX_AGE_MS - 1 }),
    'from the future': (r) => JSON.stringify({ ...r, updatedAt: NOW + 10 * 60 * 1000 })
  };
  for (const [name, make] of Object.entries(bad)) {
    const storage = good();
    storage.setItem(store.KEY, make(stored(storage)));
    assert.strictEqual(store.read(storage, NOW + 1000), null, name);
    assert.strictEqual(storage.data.size, 0, `${name}: deleted`);
  }
});

test('a record from just under a day ago is still good', () => {
  const storage = good();
  assert.ok(store.read(storage, NOW + store.MAX_AGE_MS - 1000));
});

test('a write that is not valid stores nothing and removes the old record', () => {
  const storage = good();
  assert.strictEqual(store.write(storage, { ...fields, src: 'javascript:alert(1)' }, NOW), null);
  assert.strictEqual(storage.data.size, 0);
  assert.strictEqual(store.write(storage, { ...fields, pageUrl: 'https://evil.example/' }, NOW), null);
  assert.strictEqual(storage.data.size, 0);
});

test('clear removes the record and is safe when there is none', () => {
  const storage = good();
  store.clear(storage);
  assert.strictEqual(storage.data.size, 0);
  store.clear(storage);
  assert.strictEqual(store.read(storage, NOW), null);
});

test('storage that throws is survived', () => {
  const broken = {
    getItem() { throw new Error('blocked'); },
    setItem() { throw new Error('full'); },
    removeItem() { throw new Error('blocked'); }
  };
  assert.strictEqual(store.read(broken, NOW), null);
  assert.strictEqual(store.write(broken, fields, NOW), null);
  store.clear(broken);
});

test('a tab id is made once and reused; a bad one is replaced', () => {
  const session = fakeStorage();
  const id = store.tabId(session);
  assert.match(id, /^[a-z0-9]{6,32}$/);
  assert.strictEqual(store.tabId(session), id);
  session.setItem('ts.tab', 'BAD ID');
  assert.match(store.tabId(session), /^[a-z0-9]{6,32}$/);
});
