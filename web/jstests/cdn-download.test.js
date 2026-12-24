// Run with: node --test web/jstests/
// The CDN's CloudFront Function (infra/files/cdn_download.js), run as CloudFront
// runs it: a plain script, in strict mode, whose handler gets the event.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const code = fs.readFileSync(path.join(__dirname, '../../infra/files/cdn_download.js'), 'utf8');
const handler = vm.runInNewContext('"use strict";\n' + code + '\nhandler;', {});

function run(querystring) {
  const event = {
    version: '1.0',
    context: { eventType: 'viewer-response' },
    request: { method: 'GET', uri: '/archives/a.mp3', querystring, headers: {}, cookies: {} },
    response: {
      statusCode: 200,
      statusDescription: 'OK',
      headers: { 'content-type': { value: 'audio/mpeg' } },
      cookies: {}
    }
  };
  return handler(event);
}

function disposition(querystring) {
  const header = run(querystring).headers['content-disposition'];
  return header && header.value;
}

test('without ?dl the response is unchanged', () => {
  const response = run({});
  assert.deepStrictEqual(Object.keys(response.headers), ['content-type']);
  assert.strictEqual(disposition({ other: { value: 'x' } }), undefined);
});

test('?dl names the download, whether CloudFront hands the value over encoded or not', () => {
  const expected = 'attachment; filename="Sefer Yehoshua Perek 1.mp3"; ' +
    "filename*=UTF-8''Sefer%20Yehoshua%20Perek%201.mp3";
  assert.strictEqual(disposition({ dl: { value: 'Sefer%20Yehoshua%20Perek%201.mp3' } }), expected);
  assert.strictEqual(disposition({ dl: { value: 'Sefer+Yehoshua+Perek+1.mp3' } }), expected);
  assert.strictEqual(disposition({ dl: { value: 'Sefer Yehoshua Perek 1.mp3' } }), expected);
});

test('an empty ?dl still downloads, under the file\'s own name', () => {
  assert.strictEqual(disposition({ dl: { value: '' } }), 'attachment');
});

test('a Hebrew name keeps an ASCII fallback and the real name in filename*', () => {
  const value = disposition({ dl: { value: encodeURIComponent('תהלים 23.mp3') } });
  assert.strictEqual(value,
    'attachment; filename="_____ 23.mp3"; filename*=UTF-8\'\'' + encodeURIComponent('תהלים 23.mp3'));
});

test('quotes, slashes, control characters and header tricks are removed', () => {
  const value = disposition({ dl: { value: encodeURIComponent('a"b\\c/d\r\nSet-Cookie: x=1;%e.mp3') } });
  assert.strictEqual(value, 'attachment; filename="abcdSet-Cookie: x=1;e.mp3"; ' +
    "filename*=UTF-8''abcdSet-Cookie%3A%20x%3D1%3Be.mp3");
  assert.ok(!/[\r\n]/.test(value));
});

test('text that is not valid percent-encoding is used as it is', () => {
  assert.strictEqual(disposition({ dl: { value: '100%.mp3' } }),
    'attachment; filename="100.mp3"; filename*=UTF-8\'\'100.mp3');
});

test('a long name is cut to 150 characters', () => {
  const value = disposition({ dl: { value: 'x'.repeat(400) } });
  assert.strictEqual(value, 'attachment; filename="' + 'x'.repeat(150) + '"; filename*=UTF-8\'\'' + 'x'.repeat(150));
});
